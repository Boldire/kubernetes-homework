import os
import time
import socket
import logging
import requests
from concurrent.futures import ThreadPoolExecutor
from flask import Flask, jsonify, request

app = Flask(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

APP_VERSION = "2.0"

@app.route('/api/message', methods=['GET'])
def message():
    return jsonify({
        "message": "Hello from Python v2.0!",
        "application": "Kubernetes homework"
    })

@app.route('/api/info', methods=['GET'])
def info():
    return jsonify({
        "hostname": socket.gethostname(),
        "version": APP_VERSION
    })

@app.route('/api/compute', methods=['GET'])
def compute():
    try:
        seconds = float(request.args.get('seconds', 5))
    except ValueError:
        seconds = 5.0
    seconds = min(max(seconds, 0.1), 15.0)  # Max 15 másodperc

    start_time = time.time()
    count = 0
    num = 2
    # CPU-intenzív prímszámkeresés a megadott ideig
    while (time.time() - start_time) < seconds:
        is_prime = True
        for i in range(2, int(num ** 0.5) + 1):
            if num % i == 0:
                is_prime = False
                break
        if is_prime:
            count += 1
        num += 1

    execution_time = round(time.time() - start_time, 2)
    return jsonify({
        "hostname": socket.gethostname(),
        "execution_time": execution_time,
        "calculation": "prime numbers",
        "result": count
    })

@app.route('/health', methods=['GET'])
def health():
    return jsonify({"status": "ok"}), 200


def send_compute_request(url, duration):
    try:
        resp = requests.get(f"{url}/api/compute?seconds={duration}", timeout=duration + 10)
        logging.info(f"Status: {resp.status_code}, Response: {resp.json()}")
    except Exception as e:
        logging.error(f"Request failed: {e}")


def run_load_generator():
    backend_url = os.getenv("BACKEND_URL", "http://localhost:5000")
    request_interval = float(os.getenv("REQUEST_INTERVAL", "1"))
    compute_duration = float(os.getenv("COMPUTE_DURATION", "5"))
    concurrent_requests = int(os.getenv("CONCURRENT_REQUESTS", "3"))

    logging.info(f"Starting load-generator -> URL: {backend_url}, interval: {request_interval}s, "
                 f"duration: {compute_duration}s, concurrency: {concurrent_requests}")

    with ThreadPoolExecutor(max_workers=concurrent_requests) as executor:
        while True:
            futures = [
                executor.submit(send_compute_request, backend_url, compute_duration)
                for _ in range(concurrent_requests)
            ]
            for f in futures:
                f.result()
            time.sleep(request_interval)


if __name__ == '__main__':
    mode = os.getenv("APP_MODE", "server")
    if mode == "load-generator":
        run_load_generator()
    else:
        app.run(host='0.0.0.0', port=5000)

