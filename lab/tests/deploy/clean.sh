#!/bin/bash
# removes only what e1/e2/e3 made
docker rm -f dep-svc dep-a dep-b 2>/dev/null
umount -l /srv/pglab/local/ext4/dep/views/a/view 2>/dev/null; umount -l /srv/pglab/local/ext4/dep/views/b/view 2>/dev/null; umount -l /srv/pglab/local/ext4/dep/views 2>/dev/null
rm -rf /srv/pglab/local/ext4/dep /srv/pglab/nasdisk/ext4/dep
