#!/usr/bin/env bash
# 서버(리눅스)용: .env가 없으면 만들고(무작위 비밀값, 가짜 LLM) docker compose로 띄운다. 이미 있는 .env는 건드리지 않는다.
set -e
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  cp .env.example .env
  pw=$(openssl rand -hex 6)
  sed -i "s/^SEED_PASSWORD=.*/SEED_PASSWORD=$pw/; s/^JWT_SECRET=.*/JWT_SECRET=$(openssl rand -hex 32)/; s/^SERVICE_TOKEN=.*/SERVICE_TOKEN=$(openssl rand -hex 24)/" .env
  echo ".env를 새로 만들었습니다(가짜 LLM 모드). 관리자 비밀번호(이 서버 전용): $pw"
  echo "진짜 LLM 키·주소는 이 서버의 .env에 직접 채우세요(레포에는 없습니다)."
fi
docker compose up -d --build
echo "접속: http://서버IP:${WEB_PORT:-8080}/   관리자: /admin   (서버 방화벽에서 포트를 열어야 합니다)"
