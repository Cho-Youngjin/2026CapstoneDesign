package com.travelfootsteps.device_probe

import android.content.Context
import io.flutter.plugin.common.MethodChannel

/**
 * 알람 → Dart 다리(2026-11-20 수면 체제 설계 4-1 WakeHub). 플러그인은 엔진(화면 isolate·서비스 isolate)마다 따로 붙어
 * 채널이 둘이다. 그래서 알람을 받을 채널을 서비스 isolate가 스스로 등록하고([register]), 여기서는 그 채널 하나만 기억한다.
 * 모든 메서드는 메인 스레드에서 부른다(알람 수신기·채널 핸들러·센서 콜백 모두 메인 스레드다).
 */
object WakeHub {
    const val WAKE_TAG = "footstep:wake"
    private const val WAKE_HOLD_MS = 10_000L

    private var target: MethodChannel? = null

    /** 아직 Dart가 응답하지 않은 알람 수. 0이 될 때만 footstep:wake를 놓는다(알람이 겹쳐도 먼저 놓지 않게). */
    private var pending = 0

    fun register(channel: MethodChannel) {
        target = channel
    }

    fun unregister(channel: MethodChannel) {
        if (target !== channel) return
        target = null
        // 엔진이 onWake 응답 전에 사라지면 Flutter는 그 응답 콜백을 부르지 않는다. pending이 남으면 다음 기록에서
        // 0이 되지 못해 깰 때마다 footstep:wake가 10초 타임아웃까지 잡힌다. 받을 곳이 없어졌으니 세기를 0으로 되돌리고 놓는다.
        pending = 0
        WakeHolds.release(WAKE_TAG)
    }

    fun isTarget(channel: MethodChannel): Boolean = target === channel

    fun onAlarm(context: Context, firedAtMs: Long, scheduledAtMs: Long) {
        // 1. 시스템은 onReceive 동안만 알람 wakelock을 잡는다. 돌아가기 전에 우리 것을 잡는다.
        pending++
        WakeHolds.acquire(context, WAKE_TAG, WAKE_HOLD_MS)
        if (target == null) {
            // 기록이 끝났거나 시스템이 서비스를 다시 띄우는 중에 남은 알람이다. 깨우기만 하고 아무 일도 하지 않는다.
            done()
            return
        }
        // 2. 걸음 센서 FIFO를 비운다(완료 콜백 또는 300ms).
        StepSensors.flush { flushTimedOut ->
            val channel = target
            if (channel == null) {
                done()
                return@flush
            }
            val args = mapOf(
                "firedAtMs" to firedAtMs,
                "scheduledAtMs" to scheduledAtMs,
                "flushTimedOut" to flushTimedOut,
                "steps" to StepSensors.drain(),
            )
            // 3. Dart에 알린다. 4. 응답이 오면(성공·실패 모두) 놓는다. Dart는 다음 알람을 건 뒤에 응답한다.
            channel.invokeMethod("onWake", args, object : MethodChannel.Result {
                override fun success(result: Any?) = done()
                override fun error(errorCode: String, errorMessage: String?, errorDetails: Any?) = done()
                override fun notImplemented() = done()
            })
        }
    }

    private fun done() {
        pending = (pending - 1).coerceAtLeast(0)
        if (pending == 0) WakeHolds.release(WAKE_TAG)
    }
}
