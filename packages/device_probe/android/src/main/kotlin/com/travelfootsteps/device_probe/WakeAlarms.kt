package com.travelfootsteps.device_probe

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.SystemClock

/**
 * 정확 알람 하나(2026-11-20 수면 체제 설계 4-1 WakeAlarms). 다음에 깰 시각을 늘 하나만 건다 — 같은 PendingIntent로 다시
 * 걸면 앞 알람이 바뀐다. 알람은 exported=false인 [WakeAlarmReceiver]를 부른다.
 * 배터리 최적화에서 제외된 앱은 정확 알람 권한 없이도 정확 알람을 걸 수 있고 Doze 할당량도 받지 않는다. AlarmManager는
 * 5초보다 가까운 알람을 5초 뒤로 민다(그래서 Dart가 5초 안의 일은 짧은 wakelock과 타이머로 처리한다).
 */
object WakeAlarms {
    const val ACTION_WAKE = "com.travelfootsteps.WAKE"
    const val EXTRA_SCHEDULED_AT_MS = "scheduledAtMs"
    private const val REQUEST_CODE = 7102

    /** 정확 알람을 걸 수 있는가. Android 12(S) 전에는 늘 된다. 배터리 최적화에서 제외된 앱은 권한 없이도 true다. */
    fun canScheduleExact(context: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarmManager(context).canScheduleExactAlarms()

    /**
     * [atEpochMs](UTC epoch ms)에 깨운다. AlarmManager에는 부팅 후 경과 시간(ELAPSED_REALTIME_WAKEUP)으로 건다 — 걸어 둔
     * 사이에 벽시계가 바뀌어도(시간대·NTP) 깨는 때가 밀리지 않게, 지금의 epoch ↔ 경과 시간 차이로 바꿔 건다.
     * 정확 알람을 걸 수 없으면 SecurityException을 던진다. 부정확한 알람으로 조용히 바꾸지 않는다(설계 4-1).
     */
    fun arm(context: Context, atEpochMs: Long) {
        val manager = alarmManager(context)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !manager.canScheduleExactAlarms()) {
            throw SecurityException("정확 알람을 걸 수 없다(배터리 최적화 제외가 아니고 정확 알람 권한도 없다)")
        }
        val triggerElapsed =
            SystemClock.elapsedRealtime() + (atEpochMs - System.currentTimeMillis()).coerceAtLeast(0L)
        manager.setExactAndAllowWhileIdle(
            AlarmManager.ELAPSED_REALTIME_WAKEUP,
            triggerElapsed,
            pendingIntent(context, atEpochMs),
        )
    }

    fun disarm(context: Context) {
        val existing = PendingIntent.getBroadcast(
            context,
            REQUEST_CODE,
            wakeIntent(context),
            PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        ) ?: return
        alarmManager(context).cancel(existing)
        existing.cancel()
    }

    /** 예약 시각을 intent에 실어 보낸다 — 알람이 울렸을 때 그 알람을 걸 때의 시각을 알아 지연을 잰다. */
    private fun pendingIntent(context: Context, atEpochMs: Long): PendingIntent = PendingIntent.getBroadcast(
        context,
        REQUEST_CODE,
        wakeIntent(context).putExtra(EXTRA_SCHEDULED_AT_MS, atEpochMs),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    private fun wakeIntent(context: Context): Intent =
        Intent(context, WakeAlarmReceiver::class.java).setAction(ACTION_WAKE)

    private fun alarmManager(context: Context) = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
}
