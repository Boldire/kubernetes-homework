# Two-Tier Kubernetes Web Application (`lfrfpq`)

This repository contains a containerized two-tier web application deployed on Kubernetes with Nginx, Python (Flask), a ConfigMap-controlled load generator, Horizontal Pod Autoscaling (HPA), and a Helm chart with automated deployment.

* **Namespace / Neptun code:** `lfrfpq`
* **Backend Service Port (`RandomPort-1`):** `5337` (ClusterIP)
* **Frontend NodePort (`RandomPort-2`):** `30421` (NodePort)
* **Docker Image:** `boldire/python-homework` (`1.0` and `2.0`)

## 1. Application Overview

The application consists of three Kubernetes workloads running inside the `lfrfpq` namespace:

1. **Nginx Frontend (`nginx-frontend`):** Serves a simple HTML web interface and acts as a reverse proxy forwarding `/api/` and `/health` requests to the Python backend via Kubernetes Service DNS.
2. **Python Backend (`python-backend`):** A Flask HTTP server exposing the following endpoints:
   * `/api/message` – returns a JSON greeting message.
   * `/api/info` – returns the running Pod's hostname and application version (used to verify load balancing across replicas).
   * `/api/compute?seconds=N` – performs a CPU-intensive prime number calculation (capped at 15 seconds) to generate measurable CPU load.
   * `/health` – returns HTTP `200 OK` for Kubernetes readiness and liveness probes.
3. **Python Load Generator (`python-load-generator`):** Reuses the **exact same Docker image** as the backend, started with `APP_MODE=load-generator`. It periodically sends concurrent HTTP requests to the backend Service to trigger CPU load and HPA scaling.

## 2. Architecture

```text
Browser / HTTP Client
        │
        ▼ (NodePort: 30421)
┌───────────────────────────┐
│   Nginx Frontend (1 pod)  │◄── ConfigMap (nginx-config: nginx.conf + index.html)
│  Service: nginx-frontend  │
└─────────────┬─────────────┘
              │ HTTP via Service DNS: http://python-backend:5337
              ▼
┌───────────────────────────┐
│  Python Backend (2-5 pods)│◄── HPA (python-hpa: 50% CPU target)
│  Service: python-backend  │
└─────────────▲─────────────┘
              │ Direct HTTP requests to /api/compute
              │
┌─────────────┴─────────────┐
│ Load Generator (1 pod)    │◄── ConfigMap (load-generator-config)
│ (same image, load mode)   │
└───────────────────────────┘
```

## 3. Docker Image Creation

Both the Python backend and the load generator use the same Docker image (`boldire/python-homework`), switching behavior through the `APP_MODE` environment variable (`server` or `load-generator`).

```bash
cd python-app

# Build and push version 1.0
docker build -t boldire/python-homework:1.0 .
docker push boldire/python-homework:1.0

# Build and push version 2.0 (for rolling update test)
docker build -t boldire/python-homework:2.0 .
docker push boldire/python-homework:2.0
```

## 4. Kubernetes Deployment (Raw Manifests)

Before packaging into Helm, the application can be deployed directly with the manifests inside the `k8s/` directory:

```bash
kubectl create namespace lfrfpq
kubectl apply -f k8s/
kubectl get all -n lfrfpq
```

## 5. Load Generation

The load generator is configured entirely via the `load-generator-config` ConfigMap:

| Parameter | Description | Initial Value |
| ----- | ----- | ----- |
| `BACKEND_URL` | Internal Service URL of the backend | `http://python-backend:5337` |
| `REQUEST_INTERVAL` | Delay between request batches (seconds) | `1` |
| `COMPUTE_DURATION` | Duration of each prime calculation (seconds) | `5` |
| `CONCURRENT_REQUESTS` | Simultaneous requests per batch | `3` |

Because environment variables loaded from a ConfigMap are not automatically updated inside running containers, the deployment must be restarted after changes:

```bash
kubectl apply -f k8s/load-generator.yaml
kubectl rollout restart deployment/python-load-generator -n lfrfpq
```

## 6. Resource Management

All three deployments define explicit CPU and memory requests and limits:

| Component | CPU Request | CPU Limit | Memory Request | Memory Limit |
| ----- | ----- | ----- | ----- | ----- |
| Python Backend | `100m` | `500m` | `128Mi` | `256Mi` |
| Nginx Frontend | `50m` | `250m` | `64Mi` | `128Mi` |
| Load Generator | `50m` | `200m` | `64Mi` | `128Mi` |

* **Requests vs. Limits:** *Requests* define the guaranteed minimum resources reserved for scheduling a Pod on a node. *Limits* define the hard maximum the container is allowed to consume.
* **Exceeding CPU limit:** The container is **throttled** by the Linux kernel (slowed down), not terminated.
* **Exceeding memory limit:** The container is terminated by the kernel (**OOMKilled** – Out Of Memory) and restarted by Kubernetes.
* **Why CPU requests matter for HPA:** HPA calculates CPU utilization as a percentage of the **CPU request**, not the limit (e.g., `200m` usage on a `100m` request equals `200%`).
* **Highest CPU consumer under load:** The **Python backend** Pods, because they execute the prime number calculations.

## 7. Horizontal Pod Autoscaling (HPA)

The `python-hpa` (`autoscaling/v2`) monitors the `python-backend` Deployment and keeps the replica count between **2** and **5** based on a target average CPU utilization of **50%**.

* **Experiment A (Minimum replicas):** Under idle/low load, exactly 2 backend Pods run (`2%/50%`).
* **Experiment B (Scale up):** Under high load (`429%/50%`), HPA scales up to the maximum of **5** replicas and does not exceed it.
* **Experiment C (Scale down):** After stopping the load generator (`replicas=0`), CPU drops to `1%/50%` and after the stabilization window HPA scales back down from **5** to **2** replicas.

## 8. Fault Tolerance

* **Role of a Deployment:** Declares the desired state of the application (image, replicas, update strategy) and manages ReplicaSets.
* **Role of a ReplicaSet:** Ensures that the specified number of identical Pod replicas are always running.
* **Role of a Service:** Provides a stable virtual IP and DNS name, routing traffic only to healthy Pods matching its selector.
* **Why deleting a Pod does not break the application:** The ReplicaSet immediately detects the missing Pod and creates a replacement, while the Service continues routing traffic to the remaining healthy backend Pods.
* **Effect on HPA when a Python Pod is deleted:** The HPA target replica count does not change; the ReplicaSet simply restores the pod count to match the HPA's desired value.

## 9. Helm Chart and Automated Deployment

The entire application is packaged into the Helm chart under `helm/webapp/` (`Chart.yaml`, `values.yaml`, and `templates/`). All key parameters (image tags, replicas, ports, resources, HPA thresholds, and load-generator settings) are configurable via `values.yaml`.

### Single-command deployment

```bash
chmod +x deploy.sh
./deploy.sh
```

The `deploy.sh` script verifies that Helm is installed, creates the `lfrfpq` namespace via `--create-namespace`, installs or upgrades the `webapp` release, and prints the release status.

### Useful Helm commands

```bash
# Validate chart syntax
helm lint ./helm/webapp

# Render manifests locally
helm template webapp ./helm/webapp --namespace lfrfpq

# Inspect release and values
helm list -n lfrfpq
helm status webapp -n lfrfpq
helm get values webapp -n lfrfpq

# Uninstall release
helm uninstall webapp -n lfrfpq
```

**What happens on uninstall:** `helm uninstall` removes all resources managed by the chart (Deployments, Pods, Services, ConfigMaps, and HPA). The `lfrfpq` namespace itself remains `Active`, because Helm does not delete namespaces created with `--create-namespace` by default.

## 10. Test Results

*(All screenshots are stored inside the `screenshots/` folder at the root of the repository.)*

### Frontend and API Communication

![Nginx Frontend](screenshots/readme_frontend.png)
![Load Balancing](screenshots/readme_api_info_loadbalancing.png)

### Load Generator Experiments (4.4)

**Low Load**
![Low Load](screenshots/readme_4.4_lowload.png)

**Medium Load**
![Medium Load](screenshots/readme_4.4_mediumload.png)

**High Load**
![High Load](screenshots/readme_4.4_highload_6.2_B.png)

### HPA Experiments (6.2)

**Experiment A – Minimum Replica Count (2 replicas)**
![HPA Experiment A](screenshots/readme_6.2_A.png)

**Experiment B – Scale Up (max 5 replicas)**
![HPA Experiment B](screenshots/readme_4.4_highload_6.2_B.png)

**Experiment C – Scale Down (5 → 2 replicas)**
![HPA Experiment C](screenshots/readme_6.2_C.png)

### Fault Tolerance (7.1 & 7.2)

![Fault Tolerance](screenshots/readme_7.png)

### Configuration and Application Updates (8.1 – 8.3)

**8.1 – Nginx ConfigMap Update**
![Nginx ConfigMap Update](screenshots/readme_8.1.png)

**8.2 – Python Backend Rolling Update (1.0 → 2.0)**
![Python Rolling Update](screenshots/readme_8.2.png)

**8.3 – Load Generator ConfigMap Rollout**
![Load Generator Rollout](screenshots/readme_8.3.png)

### Helm Validation and Deployment (9.5)

**9.5 A – Helm Lint**
![Helm Lint](screenshots/readme_9.5_A.png)

**9.5 B – Helm Template**
![Helm Template](screenshots/readme_9.5_B.png)

**9.5 C – Deploy Script Install (`./deploy.sh`)**
![Helm Deploy](screenshots/readme_9.5_C.png)

**9.5 D – Inspect Release (`helm list`, `status`, `get values`)**
![Helm Inspect Release](screenshots/readme_9.5_D.png)

**9.5 E – Upgrade Release (`REVISION: 2`)**
![Helm Upgrade](screenshots/readme_9.5_E.png)

**9.5 F – Uninstall Release**
![Helm Uninstall](screenshots/readme_9.5_F.png)