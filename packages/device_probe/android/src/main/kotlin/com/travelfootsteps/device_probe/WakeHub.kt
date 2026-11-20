package com.travelfootsteps.device_probe

import android.content.Context
import android.os.SystemClock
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

    /** 응답을 기다리는 알람 하나. 울린 때(elapsedRealtime ms)와, onWake를 보낸 채널(보내기 전에는 null). */
    private class Outstanding(val firedElapsedMs: Long, var channel: MethodChannel?)

    /**
     * 아직 Dart가 응답하지 않은 알람을 id로 센다. 비었을 때만 footstep:wake를 놓는다. 수 하나로 세면 늦게 온 앞 알람의 응답이
     * 뒤 알람의 붙잡기를 풀거나, 끝내 오지 않은 응답 하나로 수가 영영 0이 되지 못한다 — 그래서 알람마다 id를 따로 둔다.
     */
    private val outstanding = HashMap<Long, Outstanding>()
    private var nextId = 0L

    fun register(channel: MethodChannel) {
        target = channel
    }

    /**
     * Dart가 알람 받기를 그만둔다. 이미 보낸 onWake는 살아 있는 엔진이 끝내 응답하므로 기다리던 알람은 그대로 둔다 — 여기서
     * 놓으면 기록을 멈추는 정리(CSV·meta.json 쓰기) 도중에 CPU가 잠들 수 있다(응답한 뒤에만 놓는다는 순서 규칙).
     */
    fun unregister(channel: MethodChannel) {
        if (target === channel) target = null
    }

    fun isTarget(channel: MethodChannel): Boolean = target === channel

    /** 다른 엔진(뒤에 시작한 기록의 서비스 isolate)이 알람을 받도록 등록해 있다 — [channel]의 엔진은 앞 기록이다. */
    fun isOwnedByOther(channel: MethodChannel): Boolean = target.let { it != null && it !== channel }

    /**
     * 엔진이 떨어졌다. Flutter는 사라진 엔진에 보낸 onWake의 응답 콜백을 부르지 않으므로 그 채널로 보낸 알람만 여기서 거둔다.
     * 다른 엔진(새로 등록된 서비스 엔진)이 기다리는 알람은 건드리지 않는다.
     */
    fun detach(channel: MethodChannel) {
        if (target === channel) target = null
        outstanding.values.removeAll { it.channel === channel }
        releaseIfIdle()
    }

    fun onAlarm(context: Context, firedAtMs: Long, scheduledAtMs: Long) {
        // 1. 시스템은 onReceive 동안만 알람 wakelock을 잡는다. 돌아가기 전에 우리 것을 잡는다.
        val nowElapsed = SystemClock.elapsedRealtime()
        prune(nowElapsed)
        val id = nextId++
        outstanding[id] = Outstanding(nowElapsed, null)
        WakeHolds.acquire(context, WAKE_TAG, WAKE_HOLD_MS)
        if (target == null) {
            // 기록이 끝났거나 시스템이 서비스를 다시 띄우는 중에 남은 알람이다. 깨우기만 하고 아무 일도 하지 않는다.
            done(id)
            return
        }
        // 2. 걸음 센서 FIFO를 비운다(완료 콜백 또는 300ms).
        StepSensors.flush { flushTimedOut ->
            val channel = target
            if (channel == null) {
                done(id)
                return@flush
            }
            val args = mapOf(
                "firedAtMs" to firedAtMs,
                "scheduledAtMs" to scheduledAtMs,
                "flushTimedOut" to flushTimedOut,
                "steps" to StepSensors.drain(),
            )
            // 엔진이 응답 없이 떨어지면 [detach]가 이 채널로 보낸 알람을 찾아 거둘 수 있게 적어 둔다.
            outstanding[id]?.channel = channel
            // 3. Dart에 알린다. 4. 응답이 오면(성공·실패 모두) 놓는다. Dart는 다음 알람을 건 뒤에 응답한다.
            channel.invokeMethod("onWake", args, object : MethodChannel.Result {
                override fun success(result: Any?) = done(id)
                override fun error(errorCode: String, errorMessage: String?, errorDetails: Any?) = done(id)
                override fun notImplemented() = done(id)
            })
        }
    }

    private fun done(id: Long) {
        outstanding.remove(id)
        prune(SystemClock.elapsedRealtime())
        releaseIfIdle()
    }

    /**
     * 울린 지 WAKE_HOLD_MS가 지난 알람은 지운다. 그 붙잡기는 이미 타임아웃으로 풀렸다. 엔진이 살아 있는데 응답이 끝내 오지 않은
     * 알람이 남아도, 다음 깨움이 그 때문에 10초 타임아웃까지 붙잡히지 않게 한다(batterystats에만 보이는 조용한 소모).
     */
    private fun prune(nowElapsedMs: Long) {
        outstanding.values.removeAll { nowElapsedMs - it.firedElapsedMs >= WAKE_HOLD_MS }
    }

    private fun releaseIfIdle() {
        if (outstanding.isEmpty()) WakeHolds.release(WAKE_TAG)
    }
}
