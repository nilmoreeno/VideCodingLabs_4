# P2 – Video Coding Lab

This repository continues our S2 API (see the S2 repo at https://github.com/AnnickRegnard/VideCodingLabs_3). It reuses the FastAPI service and FFmpeg worker container from S2; each P2 feature is added as a new endpoint.

## How to run

Requires Docker with Docker Compose v2.

```bash
# Build and start the API and the FFmpeg worker
docker compose up --build -d

# Interactive API docs (Swagger UI)
# http://localhost:8000/docs

# Run the test suite inside the API container
docker compose run --rm api pytest --cov=app --cov=services -v

# Stop everything
docker compose down
```

## Test video (Big Buck Bunny)

Put the Big Buck Bunny file in `videos/`. It is in `.gitignore`, along with every `*.mp4`, so videos are **never committed**. Everyone downloads their own copy.

## Existing endpoints

Source videos are mounted read-only at `/videos` in both containers (`./videos` on the host) and are referenced by **file name only**. Outputs are written to the shared volume and deleted after they are sent.

- `GET /version` – API version and FFmpeg version
- `GET /video/list` – list available video files
- `POST /video/resolution` – change resolution (S2 Ex 2)
- `POST /video/chroma` / `POST /video/chroma/compare` – chroma subsampling (S2 Ex 3)
- `GET /video/info` – ffprobe summary (S2 Ex 4)
- `POST /video/bbb-container` – 20 s cut + 3 audio tracks (S2 Ex 5)
- `GET /video/tracks` – track counter (S2 Ex 6)
- `POST /video/motion-vectors` – macroblocks & motion vectors (S2 Ex 7)
- `POST /video/yuv-histogram` – YUV histogram (S2 Ex 8)
- `GET /video/gop` / `POST /video/gop-compare` – GOP explorer (S2 Ex 9)
- `GET /video/audio-tracks` – audio tracks (S2 Ex 10)

## P2 Exercise status

| Exercise | Topic | Endpoint(s) | Status |
|----------|-------|-------------|--------|
| 1 |  |  | ⬜ Todo |
| 2 |  |  | ⬜ Todo |
| 3 |  |  | ⬜ Todo |
| 4 |  |  | ⬜ Todo |
| 5 |  |  | ⬜ Todo |
| 6 |  |  | ⬜ Todo |
| 7 |  |  | ⬜ Todo |
| 8 |  |  | ⬜ Todo |
| 9 |  |  | ⬜ Todo |
| 10 |  |  | ⬜ Todo |
| Bonus |  |  | ⬜ Todo |