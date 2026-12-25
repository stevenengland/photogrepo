| Lower (master) | Upper (write layer) | Options | PASS | FAIL | Failing checks |
|---|---|---|---|---|---|
| local-ext4 | ext4 | default | 58 | 0 | - |
| local-ext4 | ext4 | safe | 59 | 0 | - |
| local-xfs | ext4 | default | 58 | 0 | - |
| local-xfs | ext4 | safe | 59 | 0 | - |
| local-btrfs | ext4 | default | 58 | 0 | - |
| local-btrfs | ext4 | safe | 59 | 0 | - |
| nfs4-ext4 | ext4 | default | 56 | 2 | I, M |
| nfs4-ext4 | ext4 | safe | 58 | 1 | I |
| nfs4-xfs | ext4 | default | 56 | 2 | I, M |
| nfs4-xfs | ext4 | safe | 57 | 2 | I, M |
| nfs4-btrfs | ext4 | default | 56 | 2 | I, M |
| nfs4-btrfs | ext4 | safe | 57 | 2 | I, M |
| nfs3-ext4 | ext4 | default | 57 | 1 | I |
| nfs3-ext4 | ext4 | safe | 58 | 1 | I |
| nfs3-xfs | ext4 | default | 57 | 1 | I |
| nfs3-xfs | ext4 | safe | 58 | 1 | I |
| nfs3-btrfs | ext4 | default | 57 | 1 | I |
| nfs3-btrfs | ext4 | safe | 58 | 1 | I |
| smb-ext4 | ext4 | default | 56 | 1 | I |
| smb-ext4 | ext4 | safe | 58 | 1 | I |
| smb-xfs | ext4 | default | 55 | 3 | I, M×2 |
| smb-xfs | ext4 | safe | 54 | 5 | I, M×4 |
| smb-btrfs | ext4 | default | 53 | 5 | I, M×4 |
| smb-btrfs | ext4 | safe | 54 | 5 | I, M×4 |
| local-ext4 | xfs | default | 58 | 0 | - |
| local-ext4 | xfs | safe | 59 | 0 | - |
| local-xfs | xfs | default | 58 | 0 | - |
| local-xfs | xfs | safe | 59 | 0 | - |
| local-btrfs | xfs | default | 58 | 0 | - |
| local-btrfs | xfs | safe | 59 | 0 | - |
| nfs4-ext4 | xfs | default | 57 | 1 | I |
| nfs4-ext4 | xfs | safe | 58 | 1 | I |
| nfs4-xfs | xfs | default | 57 | 1 | I |
| nfs4-xfs | xfs | safe | 58 | 1 | I |
| nfs4-btrfs | xfs | default | 57 | 1 | I |
| nfs4-btrfs | xfs | safe | 58 | 1 | I |
| nfs3-ext4 | xfs | default | 57 | 1 | I |
| nfs3-ext4 | xfs | safe | 58 | 1 | I |
| nfs3-xfs | xfs | default | 57 | 1 | I |
| nfs3-xfs | xfs | safe | 57 | 1 | I |
| nfs3-btrfs | xfs | default | 57 | 1 | I |
| nfs3-btrfs | xfs | safe | 58 | 1 | I |
| smb-ext4 | xfs | default | 53 | 5 | I, M×4 |
| smb-ext4 | xfs | safe | 54 | 5 | I, M×4 |
| smb-xfs | xfs | default | 53 | 5 | I, M×4 |
| smb-xfs | xfs | safe | 55 | 4 | I, M×3 |
| smb-btrfs | xfs | default | 55 | 3 | I, M×2 |
| smb-btrfs | xfs | safe | 58 | 1 | I |
| local-ext4 | btrfs | default | 58 | 0 | - |
| local-ext4 | btrfs | safe | 59 | 0 | - |
| local-xfs | btrfs | default | 58 | 0 | - |
| local-xfs | btrfs | safe | 59 | 0 | - |
| local-btrfs | btrfs | default | 58 | 0 | - |
| local-btrfs | btrfs | safe | 59 | 0 | - |
| nfs4-ext4 | btrfs | default | 58 | 1 | I |
| nfs4-ext4 | btrfs | safe | 58 | 1 | I |
| nfs4-xfs | btrfs | default | 58 | 1 | I |
| nfs4-xfs | btrfs | safe | 58 | 1 | I |
| nfs4-btrfs | btrfs | default | 56 | 2 | I, M |
| nfs4-btrfs | btrfs | safe | 57 | 2 | I, M |
| nfs3-ext4 | btrfs | default | 58 | 1 | I |
| nfs3-ext4 | btrfs | safe | 58 | 1 | I |
| nfs3-xfs | btrfs | default | 58 | 1 | I |
| nfs3-xfs | btrfs | safe | 58 | 1 | I |
| nfs3-btrfs | btrfs | default | 58 | 1 | I |
| nfs3-btrfs | btrfs | safe | 58 | 1 | I |
| smb-ext4 | btrfs | default | 55 | 4 | I, M×3 |
| smb-ext4 | btrfs | safe | 58 | 1 | I |
| smb-xfs | btrfs | default | 58 | 1 | I |
| smb-xfs | btrfs | safe | 58 | 1 | I |
| smb-btrfs | btrfs | default | 56 | 3 | I, M×2 |
| smb-btrfs | btrfs | safe | 54 | 5 | I, M×4 |
| nfs4ro-ext4 (written via nfs4rw) | ext4 | safe | 56 | 3 | I, S11, S12 |
| nfs4ro-ext4 (written via disk) | ext4 | safe | 56 | 3 | I, S11, S12 |
| smbro-ext4 (written via smbrw) | ext4 | safe | 52 | 7 | I, M×4, S11, S12 |
| smbro-ext4 (written via disk) | ext4 | safe | 56 | 3 | I, S11, S12 |
| nfs4ro-xfs (written via nfs4rw) | ext4 | safe | 56 | 3 | I, S11, S12 |
| nfs4ro-xfs (written via disk) | ext4 | safe | 56 | 3 | I, S11, S12 |
| smbro-xfs (written via smbrw) | ext4 | safe | 56 | 3 | I, S11, S12 |
| smbro-xfs (written via disk) | ext4 | safe | 56 | 3 | I, S11, S12 |
| nfs4ro-btrfs (written via nfs4rw) | ext4 | safe | 56 | 3 | I, S11, S12 |
| nfs4ro-btrfs (written via disk) | ext4 | safe | 56 | 3 | I, S11, S12 |
| smbro-btrfs (written via smbrw) | ext4 | safe | 52 | 7 | I, M×4, S11, S12 |
| smbro-btrfs (written via disk) | ext4 | safe | 56 | 3 | I, S11, S12 |
| local-ext4 | nfs4-ext4 | safe | 0 | 1 | MOUNT |
| local-ext4 | nfs3-ext4 | safe | 0 | 1 | MOUNT |
| local-ext4 | smb-ext4 | safe | 0 | 1 | MOUNT |
| nfs4-ext4 | tmpfs | safe | 58 | 1 | I |
