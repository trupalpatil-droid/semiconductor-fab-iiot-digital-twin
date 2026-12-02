# Validation and scope

The consolidated source passed the following checks in a Linux environment with Python 3.13 and Node.js 22: factory/edge regression tests (14), storage/API tests (13), application tests (20), frontend behavior assertions, Python compilation and shell syntax checks. Storage tests exercise a mock database; they are not a live Azure service test. The frontend assertions check alert visibility, multiple-alarm dropdown, section order, fault-outline restoration and retention of the system error register.

To repeat, install development dependencies (`python -m pip install -r requirements-dev.txt`) in the repository virtual environment, then run each suite separately to avoid overlapping local module names:

```sh
python -m pytest -q iiot_factory_v02/tests
python -m pytest -q IIoT_Layer4_Storage/tests
python -m pytest -q IIoT_Layer5_Application/tests
node tests/test_frontend.cjs
```

The consolidated macOS and Windows scripts have not been run on those operating systems. Live broker connectivity, real Azure ingestion, prolonged outages and platform-specific shutdown behavior require deployment tests. The source includes finite queues, live-only telemetry, no full simulation checkpointing, no high-availability broker or database, and an optional physical adapter that is not commissioned. Ignition migration is not part of the released application. This is a research and educational prototype; no fab-scale performance or production readiness is claimed.
