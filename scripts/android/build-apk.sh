#!/usr/bin/env bash
# 一键构建安卓独立包，并把 APK 推到手机 Download 目录（不执行安装）。
#
#   bash scripts/android/build-apk.sh            # 构建 + 推送
#   bash scripts/android/build-apk.sh --no-push  # 只构建
#
# 前置：Android SDK 在 D:/Sdk，JDK 21 (Temurin) 在 D:/Tools/jdk21-temurin。
# 说明：JBR / Android Studio 内置 JDK 缺 jmods，编译会在 JdkImageTransform 阶段失败。

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
JDK_WIN="D:/Tools/jdk21-temurin"
JDK_BIN="/d/Tools/jdk21-temurin/bin/java.exe"
ADB="/d/Sdk/platform-tools/adb.exe"
PHONE_DIR="/sdcard/Download/cs2-sentinel.apk"

PUSH=1
[ "${1:-}" = "--no-push" ] && PUSH=0

echo "==> [1/4] 构建 App 资源 (VITE_APP_SHELL=1)"
cd "$ROOT/frontend"
npm run build:app

echo "==> [2/4] 同步到原生工程"
cd "$ROOT/mobile"
npx cap sync android

echo "==> [3/4] 编译 debug APK"
cd "$ROOT/mobile/android"
JAVA_HOME="$JDK_WIN" "$JDK_BIN" \
  -Dorg.gradle.appname=gradlew \
  -classpath "gradle/wrapper/gradle-wrapper.jar" \
  org.gradle.wrapper.GradleWrapperMain --console=plain assembleDebug

APK="$ROOT/mobile/android/app/build/outputs/apk/debug/app-debug.apk"
echo "    产物: $APK ($(du -h "$APK" | cut -f1))"

if [ "$PUSH" -eq 1 ]; then
  if "$ADB" devices | tr -d '\r' | grep -q "[[:space:]]device$"; then
    echo "==> [4/4] 推送到手机 $PHONE_DIR"
    "$ADB" push "$APK" "$PHONE_DIR"
    echo "    完成：手机上打开「文件管理 → 下载」点击安装"
  else
    echo "==> [4/4] 跳过推送：未检测到设备（插 USB 并开调试后重跑）"
  fi
else
  echo "==> [4/4] 已跳过推送 (--no-push)"
fi
