# myFoam in a container (Linux, macOS, Windows with Docker or Podman): OpenFOAM v2606 from OpenCFD's Ubuntu packages
# + the myFoam server (Python 3 + numpy). The UI opens in your own browser.
#
#   docker build -t myfoam .
#   docker run --rm -p 127.0.0.1:8642:8642 -v myfoam:/root/myFoam myfoam       # then open http://localhost:8642
#
# Publish the port to 127.0.0.1 ONLY (as above). The API runs solvers and compiles code and has no login: never use
# "-p 8642:8642", which would publish it on every network interface of the host.
# Inside the container the server listens on 0.0.0.0 — myFoam allows that only with MYFOAM_CONTAINER=1 and a
# container marker file (/.dockerenv, /run/.containerenv) — and keeps its Host/Origin/CSRF checks: the browser must
# use http://localhost:<port> or http://127.0.0.1:<port>, with the SAME port number outside and inside
# (another port: -p 127.0.0.1:9000:9000 -e MYFOAM_PORT=9000).
#
# Data: /root/myFoam (cases, your source projects, settings in /root/myFoam/.myfoam) is a volume. Libraries and
# solvers you compile go to /root/OpenFOAM: add -v myfoam-libs:/root/OpenFOAM to keep them.
# Parallel runs use OpenMPI inside the container; for big cases give it more shared memory: --shm-size=2g.
FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive
# openfoam2606-default: solvers, utilities, tutorials and the development files (wmake, g++) for the Compiler panel
ARG OPENFOAM_PKG=openfoam2606-default

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg python3 python3-numpy \
 && curl -fsSL https://dl.openfoam.com/add-debian-repo.sh | bash \
 && apt-get update \
 && apt-get install -y --no-install-recommends "${OPENFOAM_PKG}" \
 && test -f /usr/lib/openfoam/openfoam2606/etc/bashrc \
 && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/myfoam
COPY server/ server/
COPY web/ web/
COPY LICENSE NOTICE.md README.md ./

ENV HOME=/root \
    MYFOAM_CONTAINER=1 \
    MYFOAM_PORT=8642 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OMPI_ALLOW_RUN_AS_ROOT=1 \
    OMPI_ALLOW_RUN_AS_ROOT_CONFIRM=1

# settings (~/.myfoam) live in the data volume too
RUN mkdir -p /root/myFoam/cases /root/myFoam/.myfoam && ln -s /root/myFoam/.myfoam /root/.myfoam
VOLUME ["/root/myFoam"]
EXPOSE 8642

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python3 -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/' % os.environ.get('MYFOAM_PORT', '8642'), timeout=4)" || exit 1

# (a bind-mounted, empty data folder: recreate the settings folder the symlink points to)
CMD ["sh", "-c", "mkdir -p /root/myFoam/cases /root/myFoam/.myfoam && exec python3 /opt/myfoam/server/app.py --host 0.0.0.0 --port \"${MYFOAM_PORT}\""]
