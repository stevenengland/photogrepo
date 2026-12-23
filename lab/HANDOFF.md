# Handoff

Jede Session liest diese Datei zuerst und schreibt sie am Ende fort. Neueste Einträge oben.

## Stand 23.12.2026 (Cloud-Labor, vor der ersten VM-Session)

**Erledigt**

- Konzept steht: `lab/KONZEPT.md`. Epic: #30.
- Cloud-Labor gelaufen: Overlay-Verhalten (#25) und Core-Prototyp (#26). Kit unter `lab/cloud-lab-2026-12-23/`.
- Abgleich-Regeln (#27), VM-Testplan (#28) und offene Entscheidungen (#29) als Issues angelegt.

**Laufende Dienste**

- Keine. Die VM ist noch nicht eingerichtet.

**Nächste Schritte**

1. Umgebung nach #28 aufbauen, alles per Skript unter `lab/setup/`.
2. Block A: `lab/cloud-lab-2026-12-23/overlay/run_tests.sh` auf NFS, SMB, btrfs und xfs.
3. Block B: Wer hängt das Overlay ein (Dienst-Container, Docker-Volume, LXC mit `userxattr`).
4. Blöcke C und D: Immich und PhotoPrism auf der Sicht.

**Offene Fragen an den Besitzer**

- Keine neuen. Die bekannten stehen in #29.

**Vorläufige Entscheidungen**

- Keine.

**Nicht getestet im Cloud-Labor**

- Immich und PhotoPrism selbst, NFS und SMB, xfs und btrfs, echtes Docker und LXC.
