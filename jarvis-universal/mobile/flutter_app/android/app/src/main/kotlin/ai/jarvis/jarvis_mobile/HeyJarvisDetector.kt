package ai.jarvis.jarvis_mobile

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.nio.FloatBuffer

/**
 * On-device "Hey JARVIS" detector: a Kotlin port of openWakeWord's streaming pipeline
 * (https://github.com/dscripka/openWakeWord, the same models the JARVIS desktop app uses).
 *
 *   16 kHz mono PCM, 1280 samples (80 ms) per call
 *     -> melspectrogram.onnx   (mel frames, scaled x/10 + 2)
 *     -> embedding_model.onnx  (one 96-value embedding per 76-frame window, every 8 frames)
 *     -> hey_jarvis_v0.1.onnx  (score 0..1 from the last 16 embeddings)
 *
 * Audio never leaves the phone and is not stored: only the last 0.5 s of samples and a few seconds
 * of features are kept in memory. Pure JVM code, so it is unit-tested against the Python original.
 */
class HeyJarvisDetector(
    melModel: ByteArray,
    embeddingModel: ByteArray,
    wakeModel: ByteArray,
) : AutoCloseable {
    companion object {
        const val FRAME = 1280            // samples per call (80 ms)
        private const val CONTEXT = 480   // extra samples the mel model needs before each frame
        private const val MEL_BINS = 32
        private const val WINDOW = 76     // mel frames per embedding
        private const val EMB = 96
        private const val FEATURES = 16   // embeddings per prediction
        private const val MAX_MEL = 970
        private const val MAX_FEATURES = 120
    }

    private val env = OrtEnvironment.getEnvironment()
    private val opts = OrtSession.SessionOptions().apply { setIntraOpNumThreads(1); setInterOpNumThreads(1) }
    private val mel = env.createSession(melModel, opts)
    private val emb = env.createSession(embeddingModel, opts)
    private val wake = env.createSession(wakeModel, opts)
    private val wakeInput = wake.inputNames.first()

    private var tail = FloatArray(0)                       // last CONTEXT samples of the previous frames
    private val melBuf = ArrayDeque<FloatArray>()
    private val featBuf = ArrayDeque<FloatArray>()
    private var predictions = 0

    init { reset() }

    /** Start fresh (after the microphone was paused), exactly like a new openWakeWord model. */
    fun reset() {
        tail = FloatArray(0)
        melBuf.clear(); repeat(WINDOW) { melBuf.addLast(FloatArray(MEL_BINS) { 1f }) }
        featBuf.clear()
        // openWakeWord starts its feature buffer from 10 s of silence
        val silenceMel = melFrames(FloatArray(160_000))
        var i = 0
        while (i + WINDOW <= silenceMel.size) { featBuf.addLast(embedding(silenceMel.subList(i, i + WINDOW))); i += 8 }
        while (featBuf.size > MAX_FEATURES) featBuf.removeFirst()
        predictions = 0
    }

    /** Feed 1280 samples; returns the "hey jarvis" score (0..1). Around 0.5 and above means it was said. */
    fun process(frame: ShortArray): Float {
        require(frame.size == FRAME) { "frame must be $FRAME samples" }
        val samples = FloatArray(tail.size + FRAME)
        tail.copyInto(samples)
        for (k in 0 until FRAME) samples[tail.size + k] = frame[k].toFloat()
        tail = samples.copyOfRange(maxOf(0, samples.size - CONTEXT), samples.size)

        melFrames(samples).forEach { melBuf.addLast(it) }
        while (melBuf.size > MAX_MEL) melBuf.removeFirst()
        featBuf.addLast(embedding(melBuf.toList().takeLast(WINDOW)))
        while (featBuf.size > MAX_FEATURES) featBuf.removeFirst()

        val input = FloatBuffer.allocate(FEATURES * EMB)
        featBuf.toList().takeLast(FEATURES).forEach { input.put(it) }
        input.rewind()
        val score = OnnxTensor.createTensor(env, input, longArrayOf(1, FEATURES.toLong(), EMB.toLong())).use { t ->
            wake.run(mapOf(wakeInput to t)).use { r -> (r[0].value as Array<FloatArray>)[0][0] }
        }
        return if (predictions++ < 5) 0f else score
    }

    private fun melFrames(samples: FloatArray): List<FloatArray> =
        OnnxTensor.createTensor(env, FloatBuffer.wrap(samples), longArrayOf(1, samples.size.toLong())).use { t ->
            mel.run(mapOf("input" to t)).use { r ->
                @Suppress("UNCHECKED_CAST")
                val out = r[0].value as Array<Array<Array<FloatArray>>>   // [1][1][frames][32]
                out[0][0].map { row -> FloatArray(MEL_BINS) { row[it] / 10f + 2f } }
            }
        }

    private fun embedding(window: List<FloatArray>): FloatArray {
        val buf = FloatBuffer.allocate(WINDOW * MEL_BINS)
        window.forEach { buf.put(it) }
        buf.rewind()
        return OnnxTensor.createTensor(env, buf, longArrayOf(1, WINDOW.toLong(), MEL_BINS.toLong(), 1)).use { t ->
            emb.run(mapOf("input_1" to t)).use { r ->
                @Suppress("UNCHECKED_CAST")
                (r[0].value as Array<Array<Array<FloatArray>>>)[0][0][0].copyOf()   // [1][1][1][96]
            }
        }
    }

    override fun close() { mel.close(); emb.close(); wake.close(); opts.close() }
}
