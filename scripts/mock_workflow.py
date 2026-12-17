"""Start an isolated loopback service and exercise all stages of one fixture job."""
import json
from contextlib import contextmanager
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.api.contracts import read_json
from backend.api.mock_service import make_server


@contextmanager
def local_service():
    with make_server(0) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def send(base, method, path, body=None):
    request = Request(base + path, method=method,
                      data=json.dumps(body).encode() if body is not None else None,
                      headers={"Content-Type": "application/json"})
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, json.load(response)


def demo(base):
    def call(method, path, status, data=None):
        actual, body = send(base, method, path, data)
        if actual != status:
            raise RuntimeError(f"{method} {path} returned {actual}: {body}")
        return body

    event = call("POST", "/events", 201, {})
    path = "/events/" + event["eventId"]
    saved = call("PUT", path + "/scenario", 200, {
        "eventVersion": event["version"], "scenario": read_json("schemas/examples/separation.json")})
    job = call("POST", path + "/optimize", 202, {"eventVersion": saved["version"], "mode": "INITIAL"})
    job_path = "/jobs/" + job["jobId"]
    statuses = [job["status"]]
    for _ in range(2):
        job = call("GET", job_path, 200)
        statuses.append(job["status"])
    plan = call("GET", "/plans/" + job["planId"], 200)
    return {"jobStatuses": statuses, "plan": plan}


if __name__ == "__main__":
    with local_service() as url:
        print(json.dumps(demo(url), indent=2))
