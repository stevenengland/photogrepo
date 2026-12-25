#!/bin/bash
# LXC runtime for block B: Incus with a dir storage pool and a local NAT bridge.
# Docker sets the FORWARD policy to DROP, which cuts Incus containers off from the
# network; allow the Incus bridge in DOCKER-USER (re-applied after every Docker start).
set -euo pipefail
sudo incus storage show default >/dev/null 2>&1 || sudo incus admin init --minimal
sudo tee /usr/local/sbin/pglab-incus-forward >/dev/null <<'SH'
#!/bin/sh
for rule in "-i incusbr0 -j ACCEPT" "-o incusbr0 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT"; do
  iptables -C DOCKER-USER $rule 2>/dev/null || iptables -I DOCKER-USER $rule
done
SH
sudo chmod 755 /usr/local/sbin/pglab-incus-forward
sudo tee /etc/systemd/system/pglab-incus-forward.service >/dev/null <<'UNIT'
[Unit]
Description=photogrepo lab: let Incus containers through Docker's forward chain
After=docker.service incus.service
PartOf=docker.service
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/pglab-incus-forward
[Install]
WantedBy=multi-user.target docker.service
UNIT
sudo systemctl daemon-reload
sudo systemctl enable -q pglab-incus-forward.service
sudo systemctl restart pglab-incus-forward.service
sudo iptables -S DOCKER-USER
