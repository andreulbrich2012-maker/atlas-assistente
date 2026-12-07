package br.atlas.assistente.relogio

import android.content.Context
import android.media.MediaRecorder
import android.os.SystemClock
import kotlinx.coroutines.delay
import java.io.File

/**
 * Grava a fala no relógio (m4a/AAC, leve para mandar por Bluetooth) e para sozinho no silêncio.
 * O volume vem do getMaxAmplitude() a cada 100 ms: sem nenhum processamento extra.
 */
class Gravador(private val contexto: Context) {
    private var gravador: MediaRecorder? = null
    private var arquivo: File? = null
    @Volatile private var pararJa = false

    val gravando: Boolean get() = gravador != null

    fun comecar(): Boolean {
        descartar()
        pararJa = false
        val f = File(contexto.cacheDir, "fala.m4a")
        for ((taxa, bits) in listOf(16_000 to 24_000, 44_100 to 48_000)) {
            val r = MediaRecorder(contexto)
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
                return true
            } catch (e: Exception) {
                r.release()
            }
        }
        return false
    }

    /** O usuário tocou na tela: termina agora e manda. */
    fun terminar() {
        pararJa = true
    }

    /**
     * Espera a fala acabar. Devolve o arquivo, ou null se ninguém falou.
     * [aoNivel] recebe o volume (0..1) para a tela mostrar que está ouvindo.
     */
    suspend fun esperarFala(aoNivel: (Float) -> Unit): File? {
        val r = gravador ?: return null
        val inicio = SystemClock.elapsedRealtime()
        var falou = false
        var silencioDesde = 0L
        r.maxAmplitude // zera a primeira leitura
        while (true) {
            delay(100)
            val agora = SystemClock.elapsedRealtime()
            val decorrido = agora - inicio
            val amp = try {
                r.maxAmplitude
            } catch (e: Exception) {
                0
            }
            aoNivel((amp / 12_000f).coerceIn(0f, 1f))
            if (amp > LIMIAR_FALA) {
                falou = true
                silencioDesde = 0L
            } else if (amp < LIMIAR_SILENCIO) {
                if (silencioDesde == 0L) silencioDesde = agora
            } else {
                silencioDesde = 0L
            }
            val calouDepoisDeFalar = falou && silencioDesde != 0L && agora - silencioDesde >= SILENCIO_MS
            val ninguemFalou = !falou && decorrido >= ESPERA_INICIO_MS
            if (pararJa || calouDepoisDeFalar || ninguemFalou || decorrido >= MAXIMO_MS) {
                val ok = parar()
                return when {
                    !ok -> null
                    pararJa && decorrido >= 700 -> arquivo   // tocou para mandar: manda o que tiver
                    falou -> arquivo
                    else -> null
                }
            }
        }
    }

    private fun parar(): Boolean {
        val r = gravador ?: return false
        gravador = null
        return try {
            r.stop()
            true
        } catch (e: RuntimeException) {
            false
        } finally {
            r.release()
        }
    }

    fun descartar() {
        parar()
    }

    companion object {
        const val LIMIAR_FALA = 2_500
        const val LIMIAR_SILENCIO = 1_400
        const val SILENCIO_MS = 1_400L
        const val ESPERA_INICIO_MS = 7_000L
        const val MAXIMO_MS = 20_000L
    }
}
