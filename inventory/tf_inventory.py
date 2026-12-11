#!/usr/bin/env python3
import json
import os
import subprocess

tf_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../terraform/app"))
raw = subprocess.check_output(["terraform", f"-chdir={tf_dir}", "output", "-json"], text=True)
out = json.loads(raw)

inventory = {
    "db": {"hosts": ["postgres"]},
    "app": {"hosts": ["django"]},
    "all": {
        "vars": {
            "ansible_user": "ubuntu",
            "postgres_private_ip": out["postgres_private_ip"]["value"],
            "django_private_ip": out["django_private_ip"]["value"],
        }
    },
    "_meta": {
        "hostvars": {
            "postgres": {"ansible_host": out["postgres_public_ip"]["value"]},
            "django": {"ansible_host": out["django_public_ip"]["value"]},
        }
    },
}

print(json.dumps(inventory, indent=2))

