"""Identity contract used before attaching a client to an existing backend."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Handshake:
    service_name: str
    service_version: str
    ipc_protocol_version: int
    database_schema_version: int
    capabilities_version: int

    def check(self, peer: "Handshake"):
        if (
            not self.service_version
            or self != peer
            or any(
                type(v) is not int or v < 1
                for v in (
                    peer.ipc_protocol_version,
                    peer.database_schema_version,
                    peer.capabilities_version,
                )
            )
        ):
            raise RuntimeError(
                "Incompatible backend. Stop the old service and restart connected Hosts."
            )
