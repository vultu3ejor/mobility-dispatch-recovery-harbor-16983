import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "app"))
from service import build_outage

if __name__ == "__main__":
    pings, drivers, trips = build_outage(seed=416983)
    print(json.dumps({"seed": 416983, "pings": len(pings),
                      "drivers": len(drivers), "trips": len(trips)}))
