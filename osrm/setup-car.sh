#!/usr/bin/env bash
# 한국 도로 데이터를 OSRM 차도(car) 프로필로 전처리한다(osrm-car, 포트 5003, 설계 2026-12-09).
# 도보용 setup.sh와 같은 PBF를 쓰되 결과는 data-car/에 따로 둔다 — 한 폴더에 두 프로필 결과를 두면 파일 이름이 겹친다.
#
# 실행(osrm/에서): bash setup-car.sh
# data/에 PBF가 있으면 복사하고, 없으면 Geofabrik에서 받는다(약 280MB). 한국 car 전처리는 메모리를 수 GB 쓴다.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_PBF="$SCRIPT_DIR/data/south-korea.osm.pbf"
DATA_DIR="$SCRIPT_DIR/data-car"
PBF_FILE="south-korea.osm.pbf"
OSRM_BASE="south-korea.osrm"
PBF_URL="https://download.geofabrik.de/asia/south-korea-latest.osm.pbf"

mkdir -p "$DATA_DIR"
cd "$DATA_DIR"

if [ -f "$OSRM_BASE" ]; then
  echo "==> 이미 전처리된 data-car/$OSRM_BASE 가 있음. 다시 만들려면 data-car/를 지우고 재실행하세요."
  exit 0
fi

if [ ! -f "$PBF_FILE" ]; then
  if [ -f "$SRC_PBF" ]; then
    echo "==> data/의 PBF를 복사"
    cp "$SRC_PBF" "$PBF_FILE"
  else
    echo "==> 한국 OSM 데이터 다운로드 중..."
    curl -L -o "$PBF_FILE" "$PBF_URL"
  fi
fi

# osrm/osrm-backend 공식 이미지는 /opt/car.lua 프로필을 기본 내장한다.
echo "==> osrm-extract (차도 프로필)"
docker run --rm -v "$DATA_DIR:/data" osrm/osrm-backend \
  osrm-extract -p /opt/car.lua "/data/$PBF_FILE"

echo "==> osrm-partition"
docker run --rm -v "$DATA_DIR:/data" osrm/osrm-backend \
  osrm-partition "/data/$OSRM_BASE"

echo "==> osrm-customize"
docker run --rm -v "$DATA_DIR:/data" osrm/osrm-backend \
  osrm-customize "/data/$OSRM_BASE"

echo "==> 완료. 'docker compose up -d osrm-car'로 서버를 띄우세요 (http://localhost:5003)."
