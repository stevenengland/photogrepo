# lab/apps

Compose projects of the two apps on the photogrepo view. Both bind to loopback only and restart with Docker.

- `immich/`: Immich v4.0.1. The external library `/mnt/view` is a Docker volume of type `overlay`.
- `photoprism/`: PhotoPrism (build 261029). `/photoprism/originals` is a Docker volume of type `overlay`.

`.env` files hold generated passwords and are not committed; `setup/40-apps.sh` creates them from `example.env`.
Refresh cycle: `../reconciler/cycle.sh`.
