# Flask + Redis Multi-Container App (Docker Compose)

A Python Flask web app backed by Redis, containerised with Docker and run with Docker Compose. Three Flask replicas sit behind an NGINX load balancer, and Redis stores a shared visit counter on a persistent volume.

Built as a Docker learning challenge, including all three bonus tasks (persistent storage, environment variables, scaling with load balancing).

## Architecture

```
Browser ──► localhost:5000
                │
                ▼
        ┌──────────────┐
        │    NGINX     │   listens on :80 — the only published port (5000:80)
        └──────────────┘
                │  proxy_pass → upstream "app" → web:5000 (round-robin)
       ┌────────┼────────┐
       ▼        ▼        ▼
   ┌───────┐┌───────┐┌───────┐
   │ web-1 ││ web-2 ││ web-3 │   Flask on :5000, stateless
   └───────┘└───────┘└───────┘
       └────────┼────────┘
                ▼
        ┌──────────────┐
        │    Redis     │   :6379, password protected, AOF persistence
        └──────────────┘        data on the redis-data named volume
```

All services share Compose's default network and reach each other by **service name** through Docker's embedded DNS. `web` resolves to all three replica IPs, so NGINX can load balance without listing containers individually. Only NGINX publishes a port to the host.

## Screenshots 
Docker compose ps showing all containers, only proxy with a published port
![docker compose ps](images/compose-ps.png)

## Features

- **Flask app** with `/` (welcome page with a button to the counter) and `/count` (increments and shows the visit count)
- Each page shows **which replica served it** (container hostname), so load balancing is visible in the browser
- **Redis** as a shared key-value store, so all replicas show one consistent count
- **Persistent storage**: named volume + AOF (`--appendonly yes`), so the count survives `docker compose down` / `up`
- **Environment variables**: Redis host and password passed in via Compose, with the password kept in a git-ignored `.env`
- **Password-protected Redis** (`--requirepass`)
- **Scaling**: three Flask replicas (`deploy.replicas`) behind NGINX, round-robin
- **Cache-friendly Dockerfile**: dependencies installed before the app code is copied in

## Screenshots
Home page and count page showing different "Served by" values

![app](images/app-home.png)
![app](images/app-count.png)

## Project structure

```
flask_counter/
├── docker-compose.yml   # web (x3), proxy, mydb, volume
├── nginx.conf           # reverse proxy / load balancer, mounted read-only into NGINX
├── .env.example         # copy to .env and set a password
├── flask/
│   ├── Dockerfile       # app image
│   ├── app.py           # Flask routes + Redis connection
│   └── requirements.txt # flask, redis
└── redis/
    └── Dockerfile       # Redis image
```

## Running it

```bash
cp .env.example .env          # then set REDIS_PASSWORD in .env
docker compose up --build -d
```

Then open:
- http://localhost:5000 — welcome page
- http://localhost:5000/count — visit counter

## Testing

| Test | How | Expected |
|---|---|---|
| App is up | `curl localhost:5000` | Welcome message |
| Counter works | Refresh `/count` | Number increases |
| Load balancing | Refresh a few times, then `docker compose logs web` | Requests spread across `web-1`, `web-2`, `web-3` |
| Redis not exposed | `curl localhost:6379` | Connection refused |
| Password required | `docker compose exec mydb redis-cli ping` | `NOAUTH` error |
| Persistence | `docker compose down` then `up -d`, check `/count` | Count continues |
| AOF enabled | `docker compose exec mydb redis-cli -a <password> config get appendonly` | `yes` |

## Problems I hit and how I fixed them

- **`image:` vs `build:`** — I first pointed `image:` at my Dockerfile. `image:` pulls a ready-made image; `build:` builds your own. I now use both: `build:` says how to make it, `image:` names it.
- **`open Dockerfile: no such file or directory`** — Docker looks for a file called `Dockerfile` by default. My files had custom names, so I moved each into its own folder (`flask/`, `redis/`) named `Dockerfile`, which is the common convention.
- **Installing the Redis library in the Redis image** — the `redis` pip package is the Python *client*; it belongs in the Flask image. The Redis *server* comes from the `redis` base image, which has no Python at all.
- **Layer caching** — I had `RUN pip install` after `COPY . .`, so every code change re-ran pip. Copying `requirements.txt` first, installing, then copying the code means only the last layer rebuilds.
- **`Name or service not known`** — after renaming the Redis service, the app still looked for the default hostname `redis`. Service names are hostnames on the Compose network, so I set `REDIS_HOST=mydb` in Compose instead of changing the code.
- **`REDIS_ARGS` didn't work** — a tutorial said the official image reads `REDIS_ARGS`. The variable was set, but `redis-cli config get appendonly` returned `no`. I passed the flags to `redis-server` via `command:` instead. Lesson: verify, don't assume.
- **`$(REDIS_PASSWORD)` instead of `${REDIS_PASSWORD}`** — Bash habit. Compose only substitutes `${...}`; `docker compose config` showed the literal text, so Redis's password was literally `$(REDIS_PASSWORD)`.
- **Quotes became part of the password** — `- REDIS_PASSWORD="${REDIS_PASSWORD}"` in a YAML list keeps the quotes, giving `WRONGPASS`. Found it with `echo "[$REDIS_PASSWORD]"` inside the container.
- **Old code still running** — Compose settings apply on `up`, but code changes are baked into the image and need `--build`. With only `image:` set, `--build` has nothing to build.
- **Port clash when scaling** — `5000:5000` can't be published by three replicas. Each container has its own network stack, but the host only has one. Fixed by putting NGINX in front as the only published service.

## What I learned

- **Build time vs run time**: Dockerfile changes need `--build`; Compose settings just need `up`.
- **`EXPOSE` is documentation** — a port is reachable because a process listens on it; `ports:` publishes it to the host.
- **Environment variables have two stages**: `.env` fills `${VAR}` in the Compose file; `environment:` sets it inside the container, which is what the app reads.
- **Stateless replicas** + shared state in Redis are what make scaling work.