package com.travelfootsteps.device_probe

import android.content.Context
import android.os.PowerManager

/**
 * 이름 붙은 부분 wakelock(2026-11-20 수면 체제 설계 4-1 WakeHolds). 수면 체제에서 CPU를 잠깐 붙잡을 때만 쓴다.
 * - 늘 타임아웃을 준다. Dart가 놓기를 잊거나 서비스가 죽어도 그 시간이 지나면 시스템이 푼다.
 * - 참조를 세지 않는다(setReferenceCounted(false)). 같은 이름을 다시 잡으면 타임아웃만 새로 걸리고, 한 번 놓으면 풀린다.
 * - 이름(footstep:wake·fix·short·fallback)이 batterystats에 그대로 남는다.
 * 알람 수신기와 채널 핸들러가 함께 부르므로 묶어서(synchronized) 다룬다.
 */
object WakeHolds {
    private val locks = HashMap<String, PowerManager.WakeLock>()

    @Synchronized
    fun acquire(context: Context, tag: String, timeoutMs: Long) {
        val lock = locks.getOrPut(tag) {
            val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
            power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, tag).apply { setReferenceCounted(false) }
        }
        lock.acquire(timeoutMs.coerceAtLeast(1L))
    }

    @Synchronized
    fun release(tag: String) {
        val lock = locks[tag] ?: return
        if (lock.isHeld) lock.release()
    }

    @Synchronized
    fun releaseAll() {
        for (lock in locks.values) {
            if (lock.isHeld) lock.release()
        }
    }

    /** [keep] 말고 모두 놓는다(앞 기록 엔진이 남긴 Dart 몫 wakelock을 거둘 때 — 네이티브 몫 footstep:wake는 남긴다). */
    @Synchronized
    fun releaseAllExcept(keep: String) {
        for ((tag, lock) in locks) {
            if (tag != keep && lock.isHeld) lock.release()
        }
    }
}
