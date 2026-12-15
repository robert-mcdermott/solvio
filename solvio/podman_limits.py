"""Container restrictions shared by local pilots and their review contracts."""

COMMON_LIMITS = [
    "--rm",
    "--interactive",
    "--pull=never",
    "--network=none",
    "--read-only",
    "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777",
    "--user=65532:65532",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--pids-limit=64",
    "--cpus=1",
    "--memory=512m",
    "--memory-swap=512m",
    "--log-driver=none",
    "--ulimit=core=0:0",
    "--ulimit=nofile=256:256",
    "--shm-size=8m",
]

LIMITS = [
    *COMMON_LIMITS,
    "--read-only-tmpfs=false",
    "--http-proxy=false",
    "--timeout=20",
    "--image-volume=ignore",
]

SLURM_LIMITS = [
    *(
        item
        for item in LIMITS
        if not item.startswith(("--network=", "--timeout=", "--pids-limit="))
    ),
    "--pids-limit=256",
    "--hostname=solvio",
    "--init",
    "--timeout=120",
    "--tmpfs=/work:rw,nosuid,nodev,exec,size=96m,mode=1777",
]
