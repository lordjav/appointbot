"""Unit tests for utility modules."""

from datetime import datetime, time, timedelta

import httpx
import pytest
import pytz

from app.utils.retry import retry_on_failure
from app.utils.timezone import (
    BOGOTA_TZ,
    bogota_now,
    combine_date_time_bogota,
    get_day_of_week,
    is_within_24h,
    to_bogota_time,
    today_bogota,
)


class TestTimezoneUtils:
    """Tests for timezone utilities."""

    def test_bogota_now_has_correct_timezone(self) -> None:
        """Test that bogota_now returns Bogota timezone."""
        now = bogota_now()
        assert now.tzinfo is not None
        assert str(now.tzinfo) == "America/Bogota"

    def test_to_bogota_time_from_utc(self) -> None:
        """Test conversion from UTC to Bogota."""
        utc_time = pytz.UTC.localize(datetime(2026, 2, 1, 17, 0, 0))
        bogota_time = to_bogota_time(utc_time)

        # Bogota is UTC-5
        assert bogota_time.hour == 12
        assert bogota_time.day == 1

    def test_to_bogota_time_naive_assumes_utc(self) -> None:
        """Test that naive datetimes are assumed to be UTC."""
        naive_time = datetime(2026, 2, 1, 17, 0, 0)
        bogota_time = to_bogota_time(naive_time)

        # Should treat as UTC and convert to Bogota
        assert bogota_time.hour == 12

    def test_today_bogota_format(self) -> None:
        """Test today_bogota returns correct format."""
        today = today_bogota()
        # Should be YYYY-MM-DD format
        assert len(today) == 10
        assert today.count("-") == 2

    def test_is_within_24h_recent(self) -> None:
        """Test that recent timestamps are within 24h."""
        now = bogota_now()
        recent = now - timedelta(hours=23)
        assert is_within_24h(recent) is True

    def test_is_within_24h_old(self) -> None:
        """Test that old timestamps are not within 24h."""
        now = bogota_now()
        old = now - timedelta(hours=25)
        assert is_within_24h(old) is False

    def test_get_day_of_week(self) -> None:
        """Test getting day of week."""
        # February 1, 2026 is a Sunday
        dt = BOGOTA_TZ.localize(datetime(2026, 2, 1, 10, 0, 0))
        assert get_day_of_week(dt) == "sunday"

    def test_combine_date_time_bogota(self) -> None:
        """Test combining date and time."""
        result = combine_date_time_bogota("2026-02-15", time(14, 30))
        assert result.year == 2026
        assert result.month == 2
        assert result.day == 15
        assert result.hour == 14
        assert result.minute == 30
        assert str(result.tzinfo) == "America/Bogota"


class TestRetryDecorator:
    """Tests for retry decorator."""

    @pytest.mark.asyncio
    async def test_retry_succeeds_on_first_attempt(self) -> None:
        """Test function succeeds without retry."""
        call_count = 0

        @retry_on_failure(max_attempts=3)
        async def successful_func() -> str:
            nonlocal call_count
            call_count += 1
            return "success"

        result = await successful_func()
        assert result == "success"
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_retry_succeeds_after_failures(self) -> None:
        """Test function succeeds after transient failures."""
        call_count = 0

        @retry_on_failure(max_attempts=3, min_wait=0.01, max_wait=0.1)
        async def flaky_func() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                response = httpx.Response(503)
                raise httpx.HTTPStatusError("Service unavailable", request=None, response=response)
            return "success"

        result = await flaky_func()
        assert result == "success"
        assert call_count == 3

    @pytest.mark.asyncio
    async def test_retry_exhausts_attempts(self) -> None:
        """Test that retry exhausts all attempts on persistent failure."""
        call_count = 0

        @retry_on_failure(max_attempts=3, min_wait=0.01, max_wait=0.1)
        async def always_fail() -> str:
            nonlocal call_count
            call_count += 1
            response = httpx.Response(500)
            raise httpx.HTTPStatusError("Server error", request=None, response=response)

        with pytest.raises(httpx.HTTPStatusError):
            await always_fail()

        assert call_count == 3

    @pytest.mark.asyncio
    async def test_retry_does_not_retry_4xx(self) -> None:
        """Test that 4xx errors are not retried."""
        call_count = 0

        @retry_on_failure(max_attempts=3)
        async def client_error() -> str:
            nonlocal call_count
            call_count += 1
            response = httpx.Response(400)
            raise httpx.HTTPStatusError("Bad request", request=None, response=response)

        with pytest.raises(httpx.HTTPStatusError):
            await client_error()

        assert call_count == 1  # No retry on 4xx

    @pytest.mark.asyncio
    async def test_retry_handles_timeout(self) -> None:
        """Test that timeouts are retried."""
        call_count = 0

        @retry_on_failure(max_attempts=3, min_wait=0.01, max_wait=0.1)
        async def timeout_then_success() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise httpx.TimeoutException("Connection timed out")
            return "success"

        result = await timeout_then_success()
        assert result == "success"
        assert call_count == 2
