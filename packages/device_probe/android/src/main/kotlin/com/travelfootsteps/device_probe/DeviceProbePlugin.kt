package com.travelfootsteps.device_probe

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Build
import android.os.PowerManager
import io.flutter.embedding.engine.plugins.FlutterPlugin
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

/**
 * 배터리 전하량·전류와 기기 정보를 읽고(채널 device_probe), 수면 체제 기록의 정확 알람·wakelock·걸음 센서를 다룬다
 * (채널 device_probe/wake). 엔진마다 붙으므로 포그라운드 서비스 isolate에서도 동작한다.
 */
class DeviceProbePlugin : FlutterPlugin, MethodChannel.MethodCallHandler {
    private lateinit var channel: MethodChannel
    private lateinit var wakeChannel: MethodChannel
    private lateinit var context: Context

    private companion object {
        /** 알람·wakelock·걸음 센서를 바꾸는 호출. 다른 엔진이 알람을 받도록 등록해 있으면 거절한다([requireNotSuperseded]). */
        val OWNER_ONLY = setOf("arm", "disarm", "acquire", "release", "releaseAll", "startSteps", "stopSteps", "drainSteps")
    }

    override fun onAttachedToEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        context = binding.applicationContext
        channel = MethodChannel(binding.binaryMessenger, "device_probe")
        channel.setMethodCallHandler(this)
        wakeChannel = MethodChannel(binding.binaryMessenger, "device_probe/wake")
        wakeChannel.setMethodCallHandler { call, result -> onWakeCall(call, result) }
    }

    override fun onDetachedFromEngine(binding: FlutterPlugin.FlutterPluginBinding) {
        channel.setMethodCallHandler(null)
        wakeChannel.setMethodCallHandler(null)
        val wasTarget = WakeHub.isTarget(wakeChannel)
        // 이 엔진에 보낸 onWake는 이제 응답이 오지 않는다. 먼저 unregister한 엔진이어도 기다리던 알람을 거둬야 한다.
        WakeHub.detach(wakeChannel)
        if (wasTarget) {
            // 알람을 받던 서비스 엔진이 정리 없이 사라졌다. 알람·걸음 센서·wakelock이 남아 새지 않게 거둔다.
            WakeAlarms.disarm(context)
            StepSensors.stop()
            WakeHolds.releaseAll()
        }
    }

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "readBattery" -> result.success(readBattery())
            "readDevice" -> result.success(readDevice())
            else -> result.notImplemented()
        }
    }

    private fun onWakeCall(call: MethodCall, result: MethodChannel.Result) {
        try {
            if (call.method in OWNER_ONLY) requireNotSuperseded(call.method)
            when (call.method) {
                "capabilities" -> result.success(capabilities())
                "register" -> {
                    val superseded = WakeHub.isOwnedByOther(wakeChannel)
                    WakeHub.register(wakeChannel)
                    if (superseded) retirePreviousOwner()
                    result.success(null)
                }
                "unregister" -> {
                    WakeHub.unregister(wakeChannel)
                    result.success(null)
                }
                "arm" -> {
                    WakeAlarms.arm(context, call.longArg("atEpochMs"))
                    result.success(null)
                }
                "disarm" -> {
                    WakeAlarms.disarm(context)
                    result.success(null)
                }
                "acquire" -> {
                    WakeHolds.acquire(context, call.dartHoldTag(), call.longArg("timeoutMs"))
                    result.success(null)
                }
                "release" -> {
                    WakeHolds.release(call.dartHoldTag())
                    result.success(null)
                }
                "releaseAll" -> {
                    WakeHolds.releaseAll()
                    result.success(null)
                }
                "startSteps" -> result.success(
                    StepSensors.start(
                        context,
                        call.argument<Boolean>("counter") == true,
                        call.argument<Boolean>("detector") == true,
                    ),
                )
                "stopSteps" -> {
                    StepSensors.stop()
                    result.success(null)
                }
                "drainSteps" -> StepSensors.flush { timedOut ->
                    result.success(mapOf("flushTimedOut" to timedOut, "steps" to StepSensors.drain()))
                }
                else -> result.notImplemented()
            }
        } catch (e: Exception) {
            // 정확 알람을 걸 수 없으면 SecurityException이 온다. Dart가 오류로 받아 대응한다(설계 6장).
            result.error(e.javaClass.simpleName, e.message, null)
        }
    }

    private fun capabilities(): Map<String, Any?> {
        val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        return mapOf<String, Any?>(
            "canScheduleExactAlarms" to WakeAlarms.canScheduleExact(context),
            "ignoringBatteryOptimizations" to power.isIgnoringBatteryOptimizations(context.packageName),
        ) + StepSensors.describe(context)
    }

    /**
     * 알람·wakelock·걸음 센서는 프로세스에 하나씩이다. 기록을 멈춘 서비스 엔진의 정리(WakeCycle.stop)는 서비스가 멈춘 뒤에도
     * 이어진다 — flutter_foreground_task는 Dart onDestroy가 끝나야 엔진을 없애지만, 서비스는 먼저 멈춘 것으로 알려 새 기록이
     * 시작해 등록할 수 있다. 그 뒤에 닿은 앞 엔진의 disarm·stopSteps·releaseAll 등이 새 기록의 알람·걸음 센서·wakelock을
     * 거두지 않게, 다른 엔진이 알람을 받도록 등록해 있으면 거절한다(IllegalStateException → Dart 오류, 앞 기록의 meta에 남는다).
     */
    private fun requireNotSuperseded(method: String) {
        check(!WakeHub.isOwnedByOther(wakeChannel)) {
            "$method: 다른 엔진(새 기록)이 알람을 받도록 등록해 있어 이 엔진은 알람·wakelock·걸음 센서를 바꿀 수 없다"
        }
    }

    /**
     * 알람을 받던 앞 기록 엔진이 아직 정리 중인데 새 엔진이 등록했다. 앞 엔진의 disarm·stopSteps·releaseAll은 이제 거절되고
     * ([requireNotSuperseded]) 그 엔진이 떨어질 때도 대상이 아니라 거두지 않으므로, 남긴 알람·걸음 센서·Dart 몫 wakelock
     * (footstep:fallback은 최대 3시간)을 여기서 거둔다. 새 엔진은 register가 첫 호출이라(WakeCycle.attach) 아직 아무것도 걸지
     * 않았다. footstep:wake는 네이티브가 알람별로 세어 놓으므로(WakeHub) 건드리지 않는다.
     */
    private fun retirePreviousOwner() {
        WakeAlarms.disarm(context)
        StepSensors.stop()
        WakeHolds.releaseAllExcept(WakeHub.WAKE_TAG)
    }

    private fun MethodCall.longArg(name: String): Long =
        (argument<Number>(name) ?: throw IllegalArgumentException("$name 인자가 없다")).toLong()

    private fun MethodCall.stringArg(name: String): String =
        argument<String>(name) ?: throw IllegalArgumentException("$name 인자가 없다")

    /**
     * 채널로 잡거나 놓을 wakelock 이름. footstep:wake는 네이티브 몫이다(WakeHub가 알람마다 잡고 Dart 응답 뒤 놓는다). Dart가
     * 놓으면 응답을 기다리는 알람 도중(다음 알람을 걸기 전)에 CPU가 잠들 수 있고, 잡아도 다음 알람 응답 때 WakeHub가 놓아
     * 바란 만큼 붙잡지 못한다 — 둘 다 WakeHub의 알람별 셈과 어긋나므로 거절한다(IllegalArgumentException → Dart 오류).
     */
    private fun MethodCall.dartHoldTag(): String {
        val tag = stringArg("tag")
        require(tag != WakeHub.WAKE_TAG) { "${tag}은 네이티브가 알람마다 잡고 놓는다 — 채널로 잡거나 놓을 수 없다" }
        return tag
    }

    private fun readBattery(): Map<String, Any?> {
        val manager = context.getSystemService(Context.BATTERY_SERVICE) as BatteryManager
        // 지원하지 않는 속성은 Integer.MIN_VALUE를 돌려준다. null로 바꿔 Dart 쪽에서 '모름'으로 다룬다.
        fun property(id: Int): Int? = manager.getIntProperty(id).takeIf { it != Int.MIN_VALUE }

        // 수신기 없이(null) 등록하면 마지막 배터리 상태(sticky intent)만 읽고 끝난다.
        val sticky: Intent? = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = sticky?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = sticky?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
        val temperature = sticky?.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, Int.MIN_VALUE) ?: Int.MIN_VALUE
        val plugged = sticky?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0

        return mapOf(
            // 일부 기기는 미지원 전하량을 MIN_VALUE 대신 0으로 돌려준다. 0μAh는 실제 값일 수 없으므로 null(모름)로 둔다.
            // currentUa는 0이 실제 측정값일 수 있어 이 규칙을 적용하지 않는다.
            "chargeUah" to property(BatteryManager.BATTERY_PROPERTY_CHARGE_COUNTER)?.takeIf { it > 0 },
            "currentUa" to property(BatteryManager.BATTERY_PROPERTY_CURRENT_NOW),
            "levelPct" to if (level >= 0 && scale > 0) level * 100 / scale else null,
            "tempC" to if (temperature != Int.MIN_VALUE) temperature / 10.0 else null,
            "plugged" to (plugged != 0),
        )
    }

    private fun readDevice(): Map<String, Any?> {
        @Suppress("DEPRECATION")
        val info = context.packageManager.getPackageInfo(context.packageName, 0)
        return mapOf(
            "model" to "${Build.MANUFACTURER} ${Build.MODEL}",
            "sdkInt" to Build.VERSION.SDK_INT,
            "appVersion" to info.versionName,
        )
    }
}
