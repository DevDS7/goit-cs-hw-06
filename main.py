import asyncio
import os
import urllib.parse
import mimetypes
import pathlib
import logging
import json
from bson import ObjectId
import websockets
import names
import datetime

from websockets import WebSocketServerProtocol
from websockets.exceptions import ConnectionClosedOK
from http.server import HTTPServer, BaseHTTPRequestHandler
from pymongo import MongoClient

MONGO_URL = os.getenv("MONGO_URL", "mongodb://mongo:27017")
FILE_PATH = './storage/data.json'

class JSONEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, ObjectId):
            return str(o)
        if isinstance(o, datetime.datetime):
            return o.isoformat()
        return super().default(o)

def save_message(data):
    try:
        with open('./storage/data.json', 'a', encoding='utf-8') as f:
            f.write(json.dumps(data, cls=JSONEncoder) + '\n')
    except Exception as e:
        logging.error(f"Error saving message to JSON file: {e}")

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('server.log', mode='a')
    ])

# Initialize MongoDB client
client = MongoClient(MONGO_URL)
db = client.chat_app
messages_collection = db.messages

class HttpHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        pr_url = urllib.parse.urlparse(self.path)
        if pr_url.path == '/':
            self.send_html_file('./static/index.html')
        elif pr_url.path.startswith('/static/'):
            self.send_static()
        else:
            self.send_html_file('./static/error.html', 404)


    def send_static(self):
        logging.info(f"Serving static file: {self.path}")

        file_path = self.path
        if file_path.startswith('/static/'):
            file_path = file_path[len('/static/'):]

        try:
            with open(f'./static/{file_path}', 'rb') as file:
                self.send_response(200)
                mt = mimetypes.guess_type(file_path)
                if mt and mt[0]:
                    self.send_header("Content-type", mt[0])
                else:
                    self.send_header("Content-type", 'application/octet-stream')
                self.end_headers()
                self.wfile.write(file.read())
        except FileNotFoundError:
            logging.error(f"Static file not found: {file_path}")
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'Not found')

    def send_html_file(self, filename, status=200):
        self.send_response(status)
        self.send_header('Content-type', 'text/html')
        self.end_headers()
        with open(filename, 'rb') as fd:
            self.wfile.write(fd.read())

    def do_POST(self):
        if self.path == '/message':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            post_params = urllib.parse.parse_qs(post_data)

            username = post_params.get('username', [''])[0]
            message = post_params.get('message', [''])[0]

            logging.info(f"Parsed username: {username}, message: {message}")

            msg_data = {
                "date": str(datetime.datetime.now()),
                "username": username,
                "message": message
            }

            logging.info(f"Received POST message: {msg_data}")

            try:
                save_message(msg_data)
            except Exception as e:
                logging.error(f"Error saving message to DB or file: {e}")

            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'Message received and saved!')
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'Not found')

class Server:
    clients = set()

    async def register(self, ws: WebSocketServerProtocol):
        ws.name = names.get_full_name()
        self.clients.add(ws)
        logging.info(f'{ws.remote_address} connects')

    async def unregister(self, ws: WebSocketServerProtocol):
        self.clients.remove(ws)
        logging.info(f'{ws.remote_address} disconnects')

    async def send_to_clients(self, message: str):
        if self.clients:
            await asyncio.wait([client.send(message) for client in self.clients])

    async def ws_handler(self, ws: WebSocketServerProtocol):
        await self.register(ws)
        try:
            await self.distribute(ws)
        except ConnectionClosedOK:
            logging.info(f'{ws.remote_address} closed connection')
        except Exception as e:
            logging.error(f"Error in connection {ws.remote_address}: {e}")
            await self.send_to_clients(f"Error: {e}")
        finally:
            await self.unregister(ws)

    async def distribute(self, ws: WebSocketServerProtocol):
        async for message in ws:
            logging.info(f"Received message: {message}")
            try:
                msg_data = {
                    "date": str(datetime.datetime.now()),
                    "username": ws.name,
                    "message": message
                }
                messages_collection.insert_one(msg_data)
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(None, save_message, msg_data)

                await self.send_to_clients(json.dumps(msg_data))
            except Exception as e:
                logging.error(f"Error processing message: {e}")


# Main function to run the HTTP and WebSocket servers
async def main():
    ws_server_logic = Server()
    
    # HTTP server
    http_host = '0.0.0.0'
    http_port = 3000
    http_server = HTTPServer((http_host, http_port), HttpHandler)

    # WebSocket server
    ws_host = '0.0.0.0'
    ws_port = 5000

    # Loop
    loop = asyncio.get_running_loop()

    # Start HTTP server in a separate thread
    http_thread = loop.run_in_executor(None, http_server.serve_forever)
    logging.info(f"HTTP server started on http://{http_host}:{http_port}")

    async with websockets.serve(ws_server_logic.ws_handler, ws_host, ws_port) as ws_server:
        logging.info(f"WebSocket server running on ws://{ws_host}:{ws_port}")
        
        # Run the HTTP server in the main thread
        await asyncio.gather(
            http_thread,
            ws_server.wait_closed()
        )

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Server stopped")
