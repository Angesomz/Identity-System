"""Locust workload for an isolated, provisioned gallery with a consented fixture photo."""
import base64
import os
from pathlib import Path
from locust import HttpUser, between, task


class IdentityUser(HttpUser):
    wait_time = between(1, 2.5)

    def on_start(self):
        image = Path(os.environ["LOAD_PROBE_FILE"]).read_bytes()
        self.probe = base64.b64encode(image).decode()
        reply = self.client.post("/auth/login", json={"username": os.environ["LOAD_USERNAME"],
                                                     "password": os.environ["LOAD_PASSWORD"]})
        reply.raise_for_status()
        self.client.headers["Authorization"] = "Bearer " + reply.json()["access_token"]

    @task
    def identify(self):
        self.client.post("/search/identify", json={"image_base64": self.probe, "top_k": 5})

    @task
    def verify(self):
        self.client.post("/verify", json={"image_base64": self.probe, "national_id": os.environ["LOAD_CLAIM"]})
