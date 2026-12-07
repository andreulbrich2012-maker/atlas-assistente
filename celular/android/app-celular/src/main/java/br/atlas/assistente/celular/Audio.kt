package br.atlas.assistente.celular

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Build
import android.os.SystemClock
import java.io.File

/** Grava a fala em m4a (AAC) enquanto o botão está apertado. */
class Gravador(private val contexto: Context) {
    private var gravador: MediaRecorder? = null
    private var arquivo: File? = null
    private var inicio = 0L

    val gravando: Boolean get() = gravador != null

    fun comecar(): Boolean {
        descartar()
        val f = File(contexto.cacheDir, "fala.m4a")
        // tenta 16 kHz (bom para reconhecer voz e leve); se o aparelho não aceitar, 44,1 kHz
        for ((taxa, bits) in listOf(16_000 to 32_000, 44_100 to 64_000)) {
            val r = novo()
            try {
                r.setAudioSource(MediaRecorder.AudioSource.MIC)
                r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
                r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
                r.setAudioChannels(1)
                r.setAudioSamplingRate(taxa)
                r.setAudioEncodingBitRate(bits)
                r.setOutputFile(f.absolutePath)
                r.prepare()
                r.start()
                gravador = r
                arquivo = f
                inicio = SystemClock.elapsedRealtime()
                return true
            } catch (e: Exception) {
                r.release()
            }
        }
        return false
    }

    /** Para e devolve o arquivo; null se foi curto demais ou deu erro. */
    fun parar(): File? {
        val r = gravador ?: return null
        gravador = null
        val duracao = SystemClock.elapsedRealtime() - inicio
        val ok = try {
            r.stop()
            true
        } catch (e: RuntimeException) {
            false // parar logo depois de começar dá erro: não gravou nada
        } finally {
            r.release()
        }
        return if (ok && duracao >= 500) arquivo else null
    }

    fun descartar() {
        gravador?.let {
            try {
                it.stop()
            } catch (_: RuntimeException) {
            }
            it.release()
        }
        gravador = null
    }

    @Suppress("DEPRECATION")
    private fun novo(): MediaRecorder =
        if (Build.VERSION.SDK_INT >= 31) MediaRecorder(contexto) else MediaRecorder()
}

/** Toca o mp3 da resposta do Atlas. */
class Tocador {
    private var player: MediaPlayer? = null

    fun tocar(arquivo: File, aoAcabar: () -> Unit) {
        parar()
        val p = MediaPlayer()
        try {
            p.setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_ASSISTANT)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build()
            )
            p.setDataSource(arquivo.absolutePath)
            p.setOnCompletionListener {
                parar()
                aoAcabar()
            }
            p.setOnErrorListener { _, _, _ ->
                parar()
                aoAcabar()
                true
            }
            p.prepare()
            p.start()
            player = p
        } catch (e: Exception) {
            p.release()
            aoAcabar()
        }
    }

    fun parar() {
        player?.release()
        player = null
    }
}
