#!/bin/zsh
curl -s -o /dev/null --max-time 2 http://localhost:8080/ || {
  cd /Users/ljq/AGV_DigitalTwin_System
  nohup /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 -m uvicorn backend.main:app --host 0.0.0.0 --port 8080 > /tmp/backend.log 2>&1 &
  sleep 4
}
killall -9 webots webots-controller 2>/dev/null; sleep 1
open -a Webots /Users/ljq/AGV_DigitalTwin_System/digital_twin/Webots_AGV/worlds/smart_factory.wbt
echo "看板: http://localhost:8080"
