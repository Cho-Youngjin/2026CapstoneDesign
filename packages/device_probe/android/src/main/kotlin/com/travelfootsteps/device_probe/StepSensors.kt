package com.travelfootsteps.device_probe

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener2
import android.hardware.SensorManager
import android.os.Handler
import android.os.Looper
import android.os.SystemClock

/**
 * 기본 걸음 센서를 직접 듣는다(2026-11-20 수면 체제 설계 4-1 StepSensors).
 * - TYPE_STEP_COUNTER(누적 걸음)·TYPE_STEP_DETECTOR(걸음 하나)의 기본(비깨움) 센서다. CPU가 자는 동안 이벤트는 센서 FIFO에
 *   쌓였다가, 깰 때 [flush]로 꺼낸다.
 * - 이벤트는 (종류, 값, 이벤트 시각 epoch ms)로 버퍼에 모으고 [drain]으로 넘긴다.
 * - [stop]에서 반드시 등록을 푼다. pedometer 플러그인은 걸음 감지기 리스너를 풀지 않아 센서가 하루 종일 켜져 있었다
 *   (11/18·19 batterystats의 Sensor 181).
 * 등록할 때 Handler를 주지 않으므로 센서 콜백은 메인 스레드에서 돈다. 이 객체도 메인 스레드에서만 부른다.
 */
object StepSensors : SensorEventListener2 {
    const val COUNTER = "counter"
    const val DETECTOR = "detector"
    private const val FLUSH_TIMEOUT_MS = 300L

    /** 버퍼 상한. Dart가 오래 꺼내지 않아도(등록된 엔진 없음) 메모리가 끝없이 늘지 않게 오래된 것부터 버린다. */
    private const val MAX_BUFFERED = 10_000

    private val main = Handler(Looper.getMainLooper())
    private val buffer = ArrayList<Map<String, Any>>()
    private val sensors = ArrayList<Sensor>()
    private var manager: SensorManager? = null

    /** flush 완료를 기다리는 센서 type과, 끝나면 부를 함수들. 비우는 중에 들어온 요청은 같은 완료에 묶는다. */
    private val waiting = HashSet<Int>()
    private val flushCallbacks = ArrayList<(Boolean) -> Unit>()
    private val flushTimeout = Runnable { finishFlush(timedOut = true) }

    /** 기기의 기본 걸음 센서 정보. 없는 센서는 null이다. */
    fun describe(context: Context): Map<String, Any?> {
        val sm = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
        fun info(type: Int): Map<String, Any?>? {
            val sensor = sm.getDefaultSensor(type) ?: return null
            return mapOf(
                "name" to sensor.name,
                "wakeUp" to sensor.isWakeUpSensor,
                "fifoMax" to sensor.fifoMaxEventCount,
                "fifoReserved" to sensor.fifoReservedEventCount,
            )
        }
        return mapOf(
            "stepCounter" to info(Sensor.TYPE_STEP_COUNTER),
            "stepDetector" to info(Sensor.TYPE_STEP_DETECTOR),
        )
    }

    /**
     * 요청한 센서를 모두 등록했을 때만 true. 하나라도 없거나 등록하지 못하면 등록한 것까지 풀고 false다 — 누적 걸음만
     * 빠지면 보행 상태는 나오는데 걸음 수가 없어 step_budget[os]가 예산 측위를 하지 않는다. 이미 듣고 있었으면 풀고 다시
     * 등록한다(서비스가 다시 뜬 경우).
     */
    fun start(context: Context, counter: Boolean, detector: Boolean): Boolean {
        stop()
        val sm = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager
        manager = sm
        val types = ArrayList<Int>()
        if (counter) types.add(Sensor.TYPE_STEP_COUNTER)
        if (detector) types.add(Sensor.TYPE_STEP_DETECTOR)
        for (type in types) {
            val sensor = sm.getDefaultSensor(type)
            // 보고 지연 0: 깨어 있을 때는 바로 받고, 자는 동안은 비깨움 센서라 CPU를 깨우지 않고 FIFO에 쌓인다.
            if (sensor == null || !sm.registerListener(this, sensor, SensorManager.SENSOR_DELAY_NORMAL, 0)) {
                stop()
                return false
            }
            sensors.add(sensor)
        }
        return sensors.isNotEmpty()
    }

    fun stop() {
        manager?.unregisterListener(this)
        manager = null
        sensors.clear()
        // 기다리던 flush(drainSteps 응답·알람의 onWake)를 먼저 끝내 버퍼에 쌓인 걸음을 넘긴다. 버퍼를 먼저 비우면 그 응답이
        // 빈 걸음으로 가고 쌓여 있던 이벤트를 버린다. 남은 것(기다리는 flush가 없을 때)은 그 뒤에 비운다.
        finishFlush(timedOut = false)
        buffer.clear()
    }

    /** FIFO를 비우게 하고, 모든 센서의 완료 콜백이 오거나 300ms가 지나면 [done](시간 초과 여부)을 부른다. */
    fun flush(done: (Boolean) -> Unit) {
        val sm = manager
        if (sm == null || sensors.isEmpty()) {
            done(false)
            return
        }
        flushCallbacks.add(done)
        if (flushCallbacks.size > 1) return // 이미 비우는 중이다. 끝날 때 같이 부른다.
        waiting.clear()
        for (sensor in sensors) waiting.add(sensor.type)
        main.postDelayed(flushTimeout, FLUSH_TIMEOUT_MS)
        if (!sm.flush(this)) finishFlush(timedOut = true)
    }

    fun drain(): List<Map<String, Any>> {
        val out = ArrayList(buffer)
        buffer.clear()
        return out
    }

    override fun onSensorChanged(event: SensorEvent) {
        val kind = when (event.sensor.type) {
            Sensor.TYPE_STEP_COUNTER -> COUNTER
            Sensor.TYPE_STEP_DETECTOR -> DETECTOR
            else -> return
        }
        if (buffer.size >= MAX_BUFFERED) buffer.removeAt(0)
        buffer.add(mapOf("kind" to kind, "value" to event.values[0].toLong(), "tMs" to eventEpochMs(event.timestamp)))
    }

    override fun onFlushCompleted(sensor: Sensor) {
        if (flushCallbacks.isEmpty()) return
        waiting.remove(sensor.type)
        if (waiting.isEmpty()) finishFlush(timedOut = false)
    }

    override fun onAccuracyChanged(sensor: Sensor, accuracy: Int) {}

    private fun finishFlush(timedOut: Boolean) {
        main.removeCallbacks(flushTimeout)
        waiting.clear()
        if (flushCallbacks.isEmpty()) return
        val callbacks = ArrayList(flushCallbacks)
        flushCallbacks.clear()
        for (callback in callbacks) callback(timedOut)
    }

    /** 센서 timestamp(elapsedRealtimeNanos 기준 ns)를 UTC epoch ms로 바꾼다. 지금보다 미래로 나오면 지금으로 자른다. */
    private fun eventEpochMs(timestampNs: Long): Long {
        val ageMs = (SystemClock.elapsedRealtimeNanos() - timestampNs) / 1_000_000L
        return System.currentTimeMillis() - ageMs.coerceAtLeast(0L)
    }
}
