# Build the agent in a container, so that a worker needs no Go toolchain.
FROM docker.io/library/golang:1.26-alpine@sha256:4d2cf55d41880773be5cf6ad35fbdd53d3555d44e476a7892594482eac973bbe AS build
WORKDIR /src
COPY go.mod main.go files.go transfer.go driver.sh ./
RUN CGO_ENABLED=0 GOFLAGS=-mod=mod GOTOOLCHAIN=local go build -trimpath -o /solvio-agent .
FROM scratch
COPY --from=build /solvio-agent /solvio-agent
