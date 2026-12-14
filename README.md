# Multi-Node Configuration Management with Ansible (Django + PostgreSQL + Nginx TLS)

Role-based Ansible automation that configures a two-tier production web stack (**Nginx + uWSGI + Django 5** on an application host and **PostgreSQL 16** on a dedicated database host with attached AWS EBS storage), dynamically consuming host IPs directly from Terraform remote state outputs.

---

## Architecture

```mermaid
flowchart LR
    TF[("Terraform App Layer<br/>terraform output -json")] --> INV["Dynamic Inventory<br/>inventory/tf_inventory.py"]
    VAULT[("Ansible Vault<br/>AES-256 Encrypted Secrets")] --> PLAY["site.yml"]
    INV --> PLAY

    subgraph AWS["AWS VPC (eu-central-1)"]
        subgraph APP_EC2["EC2: Application Node (hosts: app)"]
            NGINX["Nginx (:80 -> :443 TLS 1.2/1.3)<br/>/static/ alias"]
            UWSGI["systemd: flowboard.service<br/>uWSGI Unix Socket (0660)"]
            VENV["Python venv + Django 5"]
            NGINX -- "unix:/run/flowboard/flowboard.sock" --> UWSGI --> VENV
        end

        subgraph DB_EC2["EC2: Database Node (hosts: db)"]
            PG["PostgreSQL 16 (:5432)<br/>scram-sha-256 pg_hba.conf"]
            EBS[("Encrypted gp3 EBS<br/>ext4 -> /var/lib/postgresql")]
            PG --- EBS
        end
    end

    PLAY -- "Roles: app, nginx" --> APP_EC2
    PLAY -- "Role: db" --> DB_EC2
    VENV -- "Private VPC IP (:5432)" --> PG
```

### Engineering Highlights

- **Zero hardcoded IPs (`tf_inventory.py`):** Custom Python dynamic inventory invokes `terraform output -json` against the Terraform application layer, automatically populating `ansible_host` public IPs and injecting `postgres_private_ip` / `django_private_ip` for internal VPC communication.
- **Encrypted secrets at rest:** Database credentials and `DJANGO_SECRET_KEY` are encrypted via **Ansible Vault (`AES256`)** and rendered to `/opt/flowboard/.env` (`0640`) with `no_log: true` enabled on sensitive tasks.
- **Persistent database storage & network hardening (`roles/db`):** Formats and mounts the dedicated EBS block device (`ext4`) to `/var/lib/postgresql` via `/etc/fstab`, provisions the database and role, and locks `pg_hba.conf` strictly to `{{ django_private_ip }}/32` using `scram-sha-256` authentication.
- **Non-privileged runtime (`roles/app` & `roles/nginx`):** Runs Django inside an isolated Python `virtualenv` under a dedicated system user (`flowboard`, `/usr/sbin/nologin`), managed by `systemd` + `uWSGI` over a `0660` Unix domain socket shared with `www-data`, fronted by Nginx enforcing HTTP → HTTPS (`301`) redirection and direct `/static/` asset serving.

---

## Repository Layout

```text
.
├── ansible.cfg                         # SSH pipelining, dynamic inventory path, privilege escalation defaults
├── site.yml                            # Top-level playbook mapping db -> [db] and app -> [app, nginx]
├── inventory/
│   └── tf_inventory.py                 # Dynamic JSON inventory reading Terraform state outputs
├── group_vars/
│   └── all/
│       ├── vars.yml                    # Non-sensitive application, socket, SSL, and DB variables
│       └── valut.yml                   # AES-256 Ansible Vault encrypted secrets
└── roles/
    ├── db/                             # EBS ext4 formatting/mounting, PostgreSQL 16 setup, pg_hba.conf
    │   ├── tasks/main.yml
    │   └── handlers/main.yml
    ├── app/                            # System packages, unprivileged user, Git deploy, venv, uWSGI, migrations
    │   ├── tasks/main.yml
    │   ├── handlers/main.yml
    │   └── templates/
    │       ├── app.service.j2          # systemd unit for uWSGI master + workers
    │       └── env.j2                  # Runtime .env template pointing to postgres_private_ip
    └── nginx/                          # TLS certificate generation, vhost provisioning, default site cleanup
        ├── tasks/
        │   ├── main.yml
        │   ├── ssl.yml
        │   └── nginx.yml
        ├── handlers/main.yml
        └── templates/
            └── vhost.conf.j2
```

---

## Prerequisites

1. **Provisioned AWS Infrastructure:** Target EC2 instances and EBS volume deployed via [`aws-terraform-infra`](https://github.com/selfzet812/aws-terraform-infra) in a sibling `../terraform/app` directory.
2. **Control Node Tools:** `ansible-core >= 2.15`, `terraform`, Python 3, and Ansible collections `community.general`, `community.postgresql`, and `ansible.posix`:
   ```bash
   ansible-galaxy collection install community.general community.postgresql ansible.posix
   ```
3. **SSH Key:** Configure your EC2 private key path in `ansible.cfg` (`private_key_file`) or pass `--private-key` on the CLI.

---

## Usage

### 1. Verify Dynamic Inventory & SSH Connectivity

```bash
# Inspect dynamically resolved hosts and private IPs from Terraform:
./inventory/tf_inventory.py

# Test connectivity across both EC2 nodes:
ansible all -m ping
```

### 2. Manage Encrypted Secrets (Ansible Vault)

```bash
# View or edit encrypted secrets:
ansible-vault view group_vars/all/valut.yml
ansible-vault edit group_vars/all/valut.yml
```

### 3. Run the Playbook

```bash
# Dry-run syntax check:
ansible-playbook site.yml --syntax-check

# Provision both database and application nodes:
ansible-playbook site.yml --ask-vault-pass
```

---

## Post-Deployment Verification

```bash
# 1. Confirm EBS volume is mounted at /var/lib/postgresql on the DB host:
ansible db -m command -a "df -h /var/lib/postgresql" --become

# 2. Verify systemd services (postgresql, flowboard, nginx) are active:
ansible db -m command -a "systemctl is-active postgresql"
ansible app -m command -a "systemctl is-active flowboard nginx"

# 3. Verify HTTP -> HTTPS redirect and end-to-end Django response:
curl -k -I http://<DJANGO_PUBLIC_IP>
curl -k -L https://<DJANGO_PUBLIC_IP>
```
