package com.travelfootsteps.device_probe

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * 정확 알람이 부르는 수신기(매니페스트에서 exported=false — 앱 밖에서 부를 수 없다). 시스템은 onReceive 동안만 알람
 * wakelock을 잡아 준다. 그래서 돌아가기 전에 [WakeHub]가 footstep:wake를 잡고, Dart가 응답할 때까지 CPU를 붙잡는다.
 * 메인 스레드에서 돈다.
 */
class WakeAlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != WakeAlarms.ACTION_WAKE) return
        val firedAtMs = System.currentTimeMillis()
        val scheduledAtMs = intent.getLongExtra(WakeAlarms.EXTRA_SCHEDULED_AT_MS, firedAtMs)
        WakeHub.onAlarm(context.applicationContext, firedAtMs, scheduledAtMs)
    }
}
