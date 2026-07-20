import logging
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qsl, urlparse

# Ensure imports work from project root
from app.infrastructure.aws.lambda_handler import handler

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("local_server")


class LambdaSimulatorHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._handle_request("GET")

    def do_POST(self):
        self._handle_request("POST")

    def _handle_request(self, method):
        parsed_path = urlparse(self.path)
        query_params = dict(parse_qsl(parsed_path.query))

        headers = {}
        for k, v in self.headers.items():
            headers[k.lower()] = v

        body = ""
        if "content-length" in headers:
            length = int(headers["content-length"])
            body = self.rfile.read(length).decode("utf-8")

        # Simulate AWS Lambda Function URL event structure
        event = {
            "requestContext": {"http": {"method": method}},
            "headers": headers,
            "queryStringParameters": query_params,
            "body": body,
            "isBase64Encoded": False,
        }

        try:
            response = handler(event, {})
            status_code = response.get("statusCode", 500)
            res_body = response.get("body", "")

            self.send_response(status_code)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(str(res_body).encode("utf-8"))

            logger.info(f"[{method}] {self.path} -> {status_code}")
        except Exception:
            logger.exception("Error calling lambda handler")
            self.send_response(500)
            self.end_headers()
            logger.info(f"[{method}] {self.path} -> 500")


def run(port=8000):
    server = HTTPServer(("0.0.0.0", port), LambdaSimulatorHandler)
    logger.info(f"Iniciando servidor local simulando Lambda en http://localhost:{port}")
    logger.info("Apunta tu túnel (Ngrok/Cloudflare) a este puerto y configura la URL en Meta.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("\nDeteniendo servidor...")
        server.server_close()
        sys.exit(0)


if __name__ == "__main__":
    run(8000)
