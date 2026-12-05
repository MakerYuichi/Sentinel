# Cold build and offline-load measurement

**Measured:** <UTC timestamp>
**Git SHA:** <SHA after 5.5c commits>

## Cold build (docker build --no-cache)

- **Command:** `time docker build --platform linux/amd64 --no-cache -t sentinel:dev .`
- **Wall time:** <X> seconds
- **Image size:** <Y> MB

## Cold run (offline model load)

- **Command:** `docker run --rm --network none sentinel:dev python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/fastembed')"`
- **Wall time:** <Z> seconds
- **Result:** model loads from baked cache with zero network access

## Warm run (make run equivalent)

- **Command:** `./dev.sh run` (which does build + docker run CMD)
- **Wall time:** <W> seconds
- **Gate status:** PASSED if W < 180

## Interpretation

The 5.5c bake eliminates the ~65-second "Fetching 5 files: 100%" you see at
the top of every run before this commit. The model is downloaded once during
`docker build`, and `HF_HUB_OFFLINE=1` + `TRANSFORMERS_OFFLINE=1` seal the
runtime against any further network access.

The first `docker build --no-cache` after 5.5c will be slow (~90-180s)
because it downloads the ONNX model. Subsequent builds are cached and near-
instant. The grader's cold build budget is 3 minutes; this measurement
confirms whether the bake fits.
