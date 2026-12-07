package br.atlas.assistente.relogio

// O bonequinho do Atlas em Compose, o mesmo da ilha do PC (hud/ilha/rosto.py): uma bolha de
// líquido branquinha sobre fundo escuro, olhos grandes pretos com brilho, sobrancelhas, boca
// pequena e bochechas rosadas.
//
// A borda é uma curva fechada de 30 pontos ligados por splines, e o raio de cada ponto recebe
// ONDAS. Cada troca de humor dá um "impulso": a bolha amassa e estica, as ondas nascem, viajam
// pela borda e se acalmam em ~0,85 s. Os traços do rosto chegam com uma mola, um tiquinho
// atrasados (olhos, depois boca, depois sobrancelhas), boiando no líquido. Ouvindo, o líquido
// sacode com a voz; falando, a boca e as ondas acompanham. Parado, nenhum quadro é desenhado
// (só a piscada, de vez em quando).
//
// O mesmo arquivo existe no app do celular (só muda o package).

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipPath
import androidx.compose.ui.graphics.drawscope.withTransform
import kotlinx.coroutines.delay
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sin
import kotlin.random.Random

/** Cores da ilha do Atlas (hud/ilha): escuro macio, cinzas suaves, rosa de bochecha. */
object Paleta {
    val Fundo = Color(0xFF0B0B0D)
    val Cartao = Color(0xFF17171A)
    val CartaoAlto = Color(0xFF1F1F24)
    val Borda = Color(0xFF26262C)
    val Texto = Color(0xFFECECEE)
    val Cinza = Color(0xFF8D8D94)
    val Apagado = Color(0xFF55555C)
    val Claro = Color(0xFFF2F2F2)      // a pílula selecionada da ilha
    val Escuro = Color(0xFF0B0B0C)     // texto em cima da pílula clara
    val Rosa = Color(0xFFFFB6D5)
    val Verde = Color(0xFF8CDCA0)
    val Laranja = Color(0xFFFFB040)
    val Vermelho = Color(0xFFFF8A8A)
}

private val Branco = Color(0xFFFAFAFC)
private val Sombra = Color(0xFFC4CCDC)
private val Tinta = Color(0xFF101014)
private val Lingua = Color(0xFFEC788C)
private val Bochecha = Color(0xFFFFA0B4)
private val GotaSuor = Color(0xFFAAD6FF)

/** Números de uma expressão (mesmos nomes do rosto.py do PC). */
data class Cara(
    val oe: Float = 1f, val od: Float = 1f, val ae: Float = 0f, val ad: Float = 0f,
    val topo: Float = 1f, val olhoLarg: Float = 1f, val olharX: Float = 0f, val olharY: Float = 0f,
    val se: Float = 0f, val sd: Float = 0f, val sIncl: Float = 0f, val sCurva: Float = 0.3f,
    val bCurva: Float = 0.35f, val bAb: Float = 0f, val bLarg: Float = 0.85f, val bTorta: Float = 0f,
    val bOnda: Float = 0f, val bochecha: Float = 0.35f, val incl: Float = 0f,
    val largura: Float = 1f, val altura: Float = 1f,
    val z: Float = 0f, val pontos: Float = 0f, val interrogacao: Float = 0f,
    val exclamacao: Float = 0f, val suor: Float = 0f,
)

val CARAS: Map<String, Cara> = mapOf(
    "neutro" to Cara(),
    "feliz" to Cara(oe = 0.9f, od = 0.9f, ae = 0.3f, ad = 0.3f, se = 0.25f, sd = 0.25f,
        bCurva = 0.9f, bAb = 0.12f, bLarg = 1f, bochecha = 0.7f),
    "muito_feliz" to Cara(oe = 0f, od = 0f, ae = 1f, ad = 1f, se = 0.45f, sd = 0.45f, sCurva = 0.6f,
        bCurva = 0.85f, bAb = 0.75f, bLarg = 1.15f, bochecha = 1f, altura = 1.04f, largura = 1.02f),
    "triste" to Cara(oe = 0.85f, od = 0.85f, topo = 0.75f, olharY = 0.45f, se = 0.15f, sd = 0.15f,
        sIncl = -1f, sCurva = 0f, bCurva = -0.75f, bLarg = 0.7f, bochecha = 0.15f,
        altura = 0.94f, largura = 1.04f),
    "bravo" to Cara(oe = 0.8f, od = 0.8f, topo = 0.55f, se = -0.35f, sd = -0.35f, sIncl = 1f,
        sCurva = -0.1f, bCurva = -0.45f, bAb = 0.08f, bLarg = 0.75f, bochecha = 0f,
        altura = 0.96f, largura = 1.05f),
    "surpreso" to Cara(oe = 1.3f, od = 1.3f, olhoLarg = 1.05f, se = 0.8f, sd = 0.8f, sCurva = 0.7f,
        bCurva = 0f, bAb = 0.85f, bLarg = 0.42f, bochecha = 0.2f, altura = 1.07f, largura = 0.96f,
        exclamacao = 1f),
    "pensando" to Cara(oe = 0.9f, od = 0.9f, olharX = 0.75f, olharY = -0.7f, se = 0.1f, sd = 0.5f,
        sIncl = 0.15f, bCurva = 0.05f, bLarg = 0.5f, bTorta = 0.7f, incl = -6f, pontos = 1f,
        bochecha = 0.2f),
    "ouvindo" to Cara(oe = 1.12f, od = 1.12f, se = 0.4f, sd = 0.4f, sCurva = 0.5f, bCurva = 0.4f,
        bAb = 0.1f, bLarg = 0.6f, incl = 5f, altura = 1.03f, largura = 0.98f),
    "falando" to Cara(se = 0.15f, sd = 0.15f, bCurva = 0.45f, bAb = 0.12f, bLarg = 0.8f,
        bochecha = 0.45f),
    "dormindo" to Cara(oe = 0f, od = 0f, ae = -0.8f, ad = -0.8f, se = -0.1f, sd = -0.1f,
        sCurva = 0.1f, bCurva = 0.1f, bAb = 0.18f, bLarg = 0.32f, bochecha = 0.45f,
        altura = 0.93f, largura = 1.06f, incl = 4f, z = 1f),
    "confuso" to Cara(oe = 1.08f, od = 0.75f, se = 0.55f, sd = -0.2f, sCurva = 0.2f, bCurva = -0.1f,
        bLarg = 0.65f, bTorta = 0.5f, bOnda = 0.9f, incl = 8f, bochecha = 0.15f, interrogacao = 1f),
    "piscadinha" to Cara(od = 0f, ad = 1f, se = 0.3f, sd = -0.1f, bCurva = 0.95f, bAb = 0.15f,
        bTorta = 0.35f, bLarg = 0.95f, bochecha = 0.7f, incl = -4f),
    "envergonhado" to Cara(oe = 0.75f, od = 0.75f, ae = 0.35f, ad = 0.35f, olharX = -0.5f,
        olharY = 0.5f, se = 0.1f, sd = 0.1f, sIncl = -0.45f, bCurva = 0.4f, bLarg = 0.5f,
        bOnda = 0.8f, bochecha = 1f, altura = 0.95f, largura = 1.03f, incl = -5f),
    "cansado" to Cara(oe = 0.45f, od = 0.45f, topo = 0.45f, ae = -0.2f, ad = -0.2f, olharY = 0.3f,
        se = -0.1f, sd = -0.1f, sIncl = -0.55f, sCurva = 0f, bCurva = -0.15f, bAb = 0.4f,
        bLarg = 0.65f, bochecha = 0.6f, altura = 0.9f, largura = 1.08f, suor = 1f),
)

private val APELIDOS = mapOf(
    "calor" to "cansado", "quente" to "cansado", "alegre" to "feliz", "contente" to "feliz",
    "raiva" to "bravo", "irritado" to "bravo", "espantado" to "surpreso", "sono" to "dormindo",
    "duvida" to "confuso", "timido" to "envergonhado", "piscando" to "piscadinha",
)

fun nomeDoHumor(humor: String?): String {
    val nome = humor.orEmpty().trim().lowercase().replace(' ', '_').replace('-', '_')
    return when {
        nome in CARAS -> nome
        APELIDOS[nome] in CARAS -> APELIDOS[nome]!!
        else -> "neutro"
    }
}

fun caraDe(humor: String?): Cara = CARAS.getValue(nomeDoHumor(humor))

// ---------------------------------------------------------------- tempos e curvas
private const val DURACAO = 0.85f        // s de uma transição do corpo (ondas nascem e se acalmam)
private const val DURACAO_TRACO = 0.5f   // s para cada traço chegar na expressão nova
private const val FIM_TRACOS = DURACAO_TRACO + 0.11f
private const val ATRASO_OLHOS = 0.05f
private const val ATRASO_BOCA = 0.08f
private const val ATRASO_SOBR = 0.11f
private const val ATRASO_ENFEITES = 0.03f

private fun suave(p0: Float): Float {
    val p = p0.coerceIn(0f, 1f)
    return if (p < 0.5f) 4 * p * p * p else 1 - (-2 * p + 2).pow(3) / 2
}

/** Mola amortecida: sai devagar, passa ~12% do alvo, volta e assenta cravada em 1. */
fun mola(p: Float): Float {
    if (p <= 0f) return 0f
    if (p >= 1f) return 1f
    return 1 - exp(-6f * p) * (1 + 6f * p) * cos(1.5f * PI.toFloat() * p)
}

/** Amassa-estica do corpo (p = 0..1 da transição): forte no começo, morre no fim. */
private fun balanco(p: Float): Float {
    if (p <= 0f || p >= 1f) return 0f
    val t = p * DURACAO
    return sin(2 * PI.toFloat() * 2.1f * t) * exp(-t / 0.36f) * (1 - p).pow(1.5f)
}

private fun m(a: Float, b: Float, f: Float) = a + (b - a) * f

/** Mistura no tempo t (s) da transição: cada grupo de traços com seu atraso e uma mola. */
fun boiar(a: Cara, b: Cara, t: Float): Cara {
    val c = mola(t / DURACAO_TRACO)
    val o = mola((t - ATRASO_OLHOS) / DURACAO_TRACO)
    val bo = mola((t - ATRASO_BOCA) / DURACAO_TRACO)
    val s = mola((t - ATRASO_SOBR) / DURACAO_TRACO)
    val e = suave((t - ATRASO_ENFEITES) / DURACAO_TRACO)
    return Cara(
        oe = m(a.oe, b.oe, o), od = m(a.od, b.od, o), ae = m(a.ae, b.ae, o), ad = m(a.ad, b.ad, o),
        topo = m(a.topo, b.topo, o), olhoLarg = m(a.olhoLarg, b.olhoLarg, o),
        olharX = m(a.olharX, b.olharX, o), olharY = m(a.olharY, b.olharY, o),
        se = m(a.se, b.se, s), sd = m(a.sd, b.sd, s), sIncl = m(a.sIncl, b.sIncl, s),
        sCurva = m(a.sCurva, b.sCurva, s),
        bCurva = m(a.bCurva, b.bCurva, bo), bAb = m(a.bAb, b.bAb, bo), bLarg = m(a.bLarg, b.bLarg, bo),
        bTorta = m(a.bTorta, b.bTorta, bo), bOnda = m(a.bOnda, b.bOnda, bo),
        bochecha = m(a.bochecha, b.bochecha, e), incl = m(a.incl, b.incl, c),
        largura = m(a.largura, b.largura, c), altura = m(a.altura, b.altura, c),
        z = m(a.z, b.z, e), pontos = m(a.pontos, b.pontos, e),
        interrogacao = m(a.interrogacao, b.interrogacao, e),
        exclamacao = m(a.exclamacao, b.exclamacao, e), suor = m(a.suor, b.suor, e),
    )
}

// ---------------------------------------------------------------- líquido
// Harmônicas das ondas da superfície: k = cristas na volta, amplitude relativa.
private val HARM_K = intArrayOf(2, 3, 4, 5, 6)
private val HARM_A = floatArrayOf(0.042f, 0.048f, 0.030f, 0.016f, 0.008f)

private class Impulso(val inicio: Float, semente: Int) {
    val fases: FloatArray
    val sentidos: FloatArray

    init {
        val r = Random(semente)
        fases = FloatArray(HARM_K.size) { r.nextFloat() * 2 * PI.toFloat() }
        sentidos = FloatArray(HARM_K.size) { if (r.nextBoolean()) 1f else -1f }
    }
}

private class Onda(val k: Int, val a: Float, val fase: Float)

private class Liquido(val sx: Float, val sy: Float, val dy: Float, val ondas: List<Onda>)

/** Estado da bolha no instante [agora] visto com [atraso] (os traços usam atraso > 0). */
private fun deformacao(
    impulsos: List<Impulso>, agora: Float, agito: Float, escuta: Float, fala: Float,
    piscar: Float, atraso: Float = 0f,
): Liquido {
    var sx = 1f
    var sy = 1f
    var dy = 0f
    val ondas = ArrayList<Onda>(24)
    for (imp in impulsos) {
        val t = agora - imp.inicio - atraso
        if (t <= 0f || t >= DURACAO) continue
        val p = t / DURACAO
        val fim = (1 - p) * (1 - p)
        val s = balanco(p)
        sx += 0.10f * s
        sy -= 0.10f * s
        dy += 3f * s
        val nasce = 1 - exp(-t / 0.07f)
        for (i in HARM_K.indices) {
            val k = HARM_K[i]
            val w = 2 * PI.toFloat() * 1.5f * (k / 2f).pow(1.5f)
            val a = HARM_A[i] * nasce * exp(-t / 0.45f) * fim
            ondas += Onda(k, a, imp.fases[i] + imp.sentidos[i] * w * t)
        }
    }
    val f = agora - atraso
    if (agito > 0.001f) {          // ouvindo/falando/pensando: o líquido não para quieto
        ondas += Onda(2, 0.020f * agito, f * 2.1f)
        ondas += Onda(3, 0.016f * agito, -f * 3.3f + 1.7f)
        ondas += Onda(4, 0.010f * agito, f * 4.6f + 0.6f)
        val respira = sin(f * 2.6f)
        sy += 0.018f * agito * respira
        sx -= 0.012f * agito * respira
    }
    if (escuta > 0.002f) {         // o usuário falando: sacode com a voz
        ondas += Onda(2, 0.045f * escuta, f * 3.4f)
        ondas += Onda(3, 0.040f * escuta, -f * 5.0f + 0.9f)
        ondas += Onda(5, 0.022f * escuta, f * 8.1f + 2.3f)
        sy += 0.05f * escuta
        sx -= 0.03f * escuta
        dy -= 2f * escuta
    }
    if (fala > 0.001f) {           // o Atlas falando: ondas ligadas à boca
        ondas += Onda(3, 0.030f * fala, f * 5.2f)
        ondas += Onda(5, 0.016f * fala, -f * 7.8f)
        ondas += Onda(2, 0.018f * fala, -f * 3.0f + 2.2f)
        sy += 0.035f * fala
        sx -= 0.018f * fala
        dy -= 1.2f * fala
    }
    if (piscar > 0f) {
        sy -= 0.012f * piscar
        sx += 0.008f * piscar
    }
    return Liquido(sx, sy, dy, ondas)
}

private fun raio(theta: Float, ondas: List<Onda>): Float {
    var r = 1f
    for (o in ondas) r += o.a * cos(o.k * theta - o.fase)
    return r.coerceIn(0.86f, 1.14f)
}

// caixa do desenho em "unidades do rosto": a bolha tem ~90 de largura e fica no meio;
// sobra espaço em volta para os enfeites (z, pontinhos, ? e !).
private const val CAIXA_L = 150f
private const val CAIXA_A = 128f
private val CAIXA_CENTRO = Offset(0f, -10f)
private val CENTRO = Offset(0f, -8f)
private const val RX = 45f
private const val RY = 43.5f
private const val PONTOS = 30

private fun bolha(q: Cara, l: Liquido): Path {
    val rx = RX * q.largura * l.sx
    val ry = RY * q.altura * l.sy
    val cx = CENTRO.x
    val cy = CENTRO.y + l.dy
    val pts = Array(PONTOS) { i ->
        val th = 2 * PI.toFloat() * i / PONTOS
        val r = raio(th, l.ondas)
        Offset(cx + rx * r * cos(th), cy + ry * r * sin(th))
    }
    // Catmull-Rom -> Bézier: borda lisa, sem quinas
    return Path().apply {
        moveTo(pts[0].x, pts[0].y)
        for (i in 0 until PONTOS) {
            val p0 = pts[(i - 1 + PONTOS) % PONTOS]
            val p1 = pts[i]
            val p2 = pts[(i + 1) % PONTOS]
            val p3 = pts[(i + 2) % PONTOS]
            val c1 = p1 + (p2 - p0) / 6f
            val c2 = p2 - (p3 - p1) / 6f
            cubicTo(c1.x, c1.y, c2.x, c2.y, p2.x, p2.y)
        }
        close()
    }
}

private fun pontoBorda(q: Cara, l: Liquido, graus: Float, fator: Float): Offset {
    val th = graus * PI.toFloat() / 180f
    val r = raio(th, l.ondas) * fator
    return Offset(CENTRO.x + RX * q.largura * l.sx * r * cos(th),
        CENTRO.y + l.dy + RY * q.altura * l.sy * r * sin(th))
}

private fun arco(q: Cara, l: Liquido, de: Float, ate: Float, fator: Float, passos: Int = 6): Path {
    val pts = (0..passos).map { pontoBorda(q, l, de + (ate - de) * it / passos, fator) }
    return Path().apply {
        moveTo(pts[0].x, pts[0].y)
        for (i in 1 until pts.size) {
            val a = pts[i - 1]
            val b = pts[i]
            if (i < pts.size - 1) {
                val meio = (a + b) / 2f
                quadraticBezierTo(a.x, a.y, meio.x, meio.y)
            } else {
                quadraticBezierTo(a.x, a.y, b.x, b.y)
            }
        }
    }
}

private fun olho(cx: Float, cy: Float, ab: Float, arco: Float, topo: Float, larg: Float): Path {
    val ew = 7f * larg
    val eh = 9.2f * ab
    val dy = -arco * 6.5f
    val cima = cy - (eh * topo) / 0.75f + dy
    val baixo = cy + eh / 0.75f + dy
    return Path().apply {
        moveTo(cx - ew, cy)
        cubicTo(cx - ew, cima, cx + ew, cima, cx + ew, cy)
        cubicTo(cx + ew, baixo, cx - ew, baixo, cx - ew, cy)
        close()
    }
}

// ---------------------------------------------------------------- composable
private class EstadoRosto(inicial: Cara) {
    var de = inicial
    var para = inicial
    var inicio = -10f                       // s do relógio do rosto em que a troca começou
    val impulsos = ArrayList<Impulso>()
    var fimAnimacao = 0f                    // até quando precisa desenhar quadros

    fun atual(agora: Float) = boiar(de, para, agora - inicio)

    fun mudar(alvo: Cara, nome: String, agora: Float) {
        if (alvo == para) return
        de = atual(agora)
        para = alvo
        inicio = agora
        impulsos.removeAll { agora - it.inicio >= DURACAO }
        while (impulsos.size >= 3) impulsos.removeAt(0)
        impulsos += Impulso(agora, nome.hashCode() xor (agora * 1000).toInt())
        fimAnimacao = max(fimAnimacao, agora + max(DURACAO, FIM_TRACOS) + 0.05f)
    }
}

/**
 * O bonequinho. [ouvindo] deixa o líquido vivo e [nivel] (0..1, volume do microfone) o sacode;
 * [falando] mexe a boca enquanto toca a voz da resposta.
 */
@Composable
fun Rosto(
    humor: String,
    modifier: Modifier = Modifier,
    falando: Boolean = false,
    ouvindo: Boolean = false,
    nivel: Float = 0f,
) {
    val nome = nomeDoHumor(humor)
    val alvo = CARAS.getValue(nome)
    val t0 = remember { System.nanoTime() }
    fun relogio() = (System.nanoTime() - t0) / 1e9f
    val estado = remember { EstadoRosto(alvo) }
    var agora by remember { mutableFloatStateOf(0f) }
    val piscar = remember { Animatable(0f) }
    val pensando = nome == "pensando"
    val vivo = falando || ouvindo || pensando

    val agito by animateFloatAsState(
        when {
            falando || ouvindo -> 1f
            pensando -> 0.45f
            else -> 0f
        },
        tween(500), label = "agito",
    )
    val escuta by animateFloatAsState(if (ouvindo) nivel.coerceIn(0f, 1f) else 0f, tween(120), label = "escuta")
    val forcaFala by animateFloatAsState(if (falando) 1f else 0f, tween(250), label = "fala")

    // um laço de quadros só enquanto há o que animar; depois para sozinho
    LaunchedEffect(alvo, vivo) {
        val t = relogio()
        estado.mudar(alvo, nome, t)
        estado.fimAnimacao = max(estado.fimAnimacao, t + 0.6f)    // agito apagando com calma
        while (true) {
            withFrameNanos { agora = (it - t0) / 1e9f }
            if (!vivo && agora > estado.fimAnimacao) break
        }
    }
    LaunchedEffect(nome == "dormindo") {
        if (nome == "dormindo") return@LaunchedEffect
        while (true) {
            delay(Random.nextLong(3000, 7000))
            piscar.animateTo(1f, tween(80))
            piscar.animateTo(0f, tween(110))
        }
    }

    Canvas(modifier) {
        val t = agora
        val boca = if (forcaFala > 0.001f) {
            // sem o volume de verdade da voz: uma "fala" que sobe e desce de um jeito natural
            val v = (0.5f + 0.5f * sin(t * 11.3f)) * (0.55f + 0.45f * sin(t * 3.7f + 1.1f))
            forcaFala * (0.15f + 0.6f * abs(v))
        } else 0f
        desenharCara(estado, t, piscar.value, agito, escuta, boca)
    }
}

private fun DrawScope.desenharCara(
    estado: EstadoRosto, agora: Float, piscar: Float, agito: Float, escuta: Float, fala: Float,
) {
    val q0 = estado.atual(agora)
    // o exagero da mola não pode passar de certos limites
    val q = q0.copy(
        oe = q0.oe.coerceAtLeast(0f), od = q0.od.coerceAtLeast(0f), bAb = q0.bAb.coerceAtLeast(0f),
        bochecha = q0.bochecha.coerceAtLeast(0f), bLarg = q0.bLarg.coerceAtLeast(0.2f),
        olhoLarg = q0.olhoLarg.coerceAtLeast(0.5f), topo = q0.topo.coerceAtLeast(0.2f),
        z = q0.z.coerceIn(0f, 1f), pontos = q0.pontos.coerceIn(0f, 1f),
        interrogacao = q0.interrogacao.coerceIn(0f, 1f), exclamacao = q0.exclamacao.coerceIn(0f, 1f),
        suor = q0.suor.coerceIn(0f, 1f),
    )
    val imp = estado.impulsos
    fun liq(atraso: Float) = deformacao(imp, agora, agito, escuta, fala, piscar, atraso)
    val escala = min(size.width / CAIXA_L, size.height / CAIXA_A)

    withTransform({
        translate(size.width / 2f, size.height / 2f)
        scale(escala, escala, pivot = Offset.Zero)
        translate(-CAIXA_CENTRO.x, -CAIXA_CENTRO.y)
    }) {
        // ---- enfeites fora do corpo (sem a inclinação)
        enfeites(q, agora)

        withTransform({ rotate(q.incl, pivot = CENTRO) }) {
            // ---- corpo: bolha de líquido com ondas andando pela borda
            val l = liq(0f)
            val corpo = bolha(q, l)
            val r = max(RX * q.largura, RY * q.altura)
            val c = Offset(CENTRO.x, CENTRO.y + l.dy)
            drawPath(
                corpo,
                Brush.radialGradient(
                    0f to Color.White, 0.55f to Branco, 0.80f to Color(0xFFEEF1F7),
                    0.93f to Color(0xFFDCE2EE), 1f to Sombra,
                    center = c + Offset(-0.08f * r, -0.16f * r), radius = r * 1.12f,
                ),
            )
            clipPath(corpo) {
                // sombra interna sutil e a luz que atravessa o líquido na borda de baixo
                drawPath(corpo, Color(0x22A0ACC4), style = Stroke(5f))
                drawPath(arco(q, l, 42f, 104f, 0.87f), Color.White.copy(alpha = 0.75f),
                    style = Stroke(2.6f, cap = StrokeCap.Round))
            }
            // brilho: reflexo curvo no alto à esquerda e uma bolinha de luz
            drawPath(arco(q, l, 194f, 232f, 0.79f), Color.White, style = Stroke(5f, cap = StrokeCap.Round))
            drawCircle(Color.White, 2.6f, pontoBorda(q, l, 248f, 0.80f))

            val ox = q.olharX * 4.5f
            val oy = q.olharY * 3.5f

            // ---- bochechas e olhos (boiam juntos)
            boiando(liq(ATRASO_OLHOS), 1.15f) {
                if (q.bochecha > 0.01f) {
                    val cor = Bochecha.copy(alpha = min(1f, 0.55f * q.bochecha))
                    for (lado in intArrayOf(-1, 1)) {
                        drawOval(cor, topLeft = Offset(lado * 29f - 7f, 5f - 4.2f), size = Size(14f, 8.4f))
                    }
                }
                val traco = Stroke(3.4f, cap = StrokeCap.Round, join = StrokeJoin.Round)
                for ((lado, abertura, arcoOlho) in listOf(Triple(-1, q.oe, q.ae), Triple(1, q.od, q.ad))) {
                    val ab = abertura * (1f - piscar)
                    val cx = lado * 17f + ox
                    val cy = -10f + oy
                    val p = olho(cx, cy, ab, arcoOlho, q.topo, q.olhoLarg)
                    drawPath(p, Tinta)
                    drawPath(p, Tinta, style = traco)
                    if (ab > 0.45f) {
                        val a = min(1f, (ab - 0.45f) / 0.3f)
                        val rr = 2.6f * min(1.3f, ab)
                        drawCircle(Color.White.copy(alpha = a), rr,
                            Offset(cx + 2.6f * q.olhoLarg, cy - 4.6f * min(ab, 1.2f) * q.topo))
                        drawCircle(Color.White.copy(alpha = a), rr * 0.45f,
                            Offset(cx - 2.4f, cy + 3.4f * min(ab, 1.2f)))
                    }
                }
            }

            // ---- sobrancelhas: tracinhos redondos (as que boiam mais atrasadas)
            boiando(liq(ATRASO_SOBR), 1.3f) {
                val traco = Stroke(3.6f, cap = StrokeCap.Round)
                for ((lado, h) in listOf(-1 to q.se, 1 to q.sd)) {
                    val cx = lado * 17f + ox * 0.5f
                    val cy = -29f - h * 7.5f + oy * 0.3f
                    val meio = 6f
                    val p = Path().apply {
                        moveTo(cx + lado * meio, cy - q.sIncl * 1.2f)
                        quadraticBezierTo(cx, cy - q.sCurva * 4.5f + q.sIncl * 0.8f,
                            cx - lado * meio, cy + q.sIncl * 3.2f)
                    }
                    drawPath(p, Tinta, style = traco)
                }
            }

            // ---- boca pequena e expressiva
            boiando(liq(ATRASO_BOCA), 1.15f) { boca(q, ox, oy, fala) }

            // ---- suor perto da testa
            if (q.suor > 0.01f) {
                val gota = Path().apply {
                    moveTo(33f, -36f)
                    cubicTo(35f, -31f, 39f, -27f, 39f, -23f)
                    cubicTo(39f, -19f, 27f, -19f, 27f, -23f)
                    cubicTo(27f, -27f, 31f, -31f, 33f, -36f)
                    close()
                }
                drawPath(gota, GotaSuor.copy(alpha = q.suor))
                drawPath(gota, Color(0xFF5A8CBE).copy(alpha = q.suor), style = Stroke(1.4f))
            }
        }
    }
}

/** Desenha um traço do rosto seguindo o líquido com atraso, como se boiasse. */
private inline fun DrawScope.boiando(l: Liquido, ganho: Float, desenho: DrawScope.() -> Unit) {
    var ox = 0f
    var oy = 0f
    for (o in l.ondas) {
        if (o.k <= 3) {
            ox += o.a * 40f * cos(o.fase) * 0.5f
            oy += o.a * 40f * sin(o.fase) * 0.5f
        }
    }
    withTransform({
        translate(ox * ganho, (l.dy + oy) * ganho)
        scale(1 + (l.sx - 1) * ganho, 1 + (l.sy - 1) * ganho, pivot = CENTRO)
    }, desenho)
}

private fun DrawScope.boca(q: Cara, ox: Float, oy: Float, fala: Float) {
    val mx = q.bTorta * 3f + ox * 0.4f
    val my = 9f + oy * 0.4f
    val mw = 8.5f * q.bLarg
    val ab = q.bAb + 0.75f * fala
    val curva = q.bCurva
    val onda = q.bOnda
    val ex = mx - mw
    val ey = my - q.bTorta * 2.5f - curva * 1.5f
    val dx = mx + mw
    val dy = my + q.bTorta * 2.5f - curva * 1.5f
    val cu = my + curva * 7.5f - ab * 4f
    val cl = my + curva * 7.5f + ab * 16f
    val p = Path().apply {
        moveTo(ex, ey)
        cubicTo(mx - mw * 0.5f, cu - onda * 5f, mx + mw * 0.5f, cu + onda * 5f, dx, dy)
    }
    val traco = Stroke(3.4f, cap = StrokeCap.Round, join = StrokeJoin.Round)
    if (ab > 0.06f) {
        p.cubicTo(mx + mw * 0.6f, cl + onda * 4f, mx - mw * 0.6f, cl - onda * 4f, ex, ey)
        p.close()
        drawPath(p, Tinta)
        drawPath(p, Tinta, style = traco)
        if (ab > 0.3f) {        // linguinha
            clipPath(p) {
                val fundo = my + curva * 7.5f + ab * 12f
                val ry = 3f + ab * 3.5f
                drawOval(Lingua, topLeft = Offset(mx - mw * 0.55f, fundo - ry), size = Size(mw * 1.1f, ry * 2f))
            }
        }
    } else {
        drawPath(p, Tinta, style = traco)
    }
}

private fun DrawScope.enfeites(q: Cara, agora: Float) {
    val branco = Color.White
    if (q.z > 0.01f) {
        val traco = Stroke(2.6f, cap = StrokeCap.Round, join = StrokeJoin.Round)
        for ((x, y, tam) in listOf(Triple(46f, -50f, 8f), Triple(60f, -66f, 11f))) {
            val p = Path().apply {
                moveTo(x, y); lineTo(x + tam, y); lineTo(x, y + tam); lineTo(x + tam, y + tam)
            }
            drawPath(p, branco.copy(alpha = q.z), style = traco)
        }
    }
    if (q.pontos > 0.01f) {
        // as bolinhas do pensamento acendem uma depois da outra, devagarinho
        val bolinhas = listOf(Triple(47f, -46f, 2.6f), Triple(57f, -54f, 3.3f), Triple(68f, -63f, 4.2f))
        bolinhas.forEachIndexed { i, (x, y, r) ->
            val onda = 0.55f + 0.45f * (0.5f + 0.5f * sin(agora * 4f - i * 0.9f))
            drawCircle(branco.copy(alpha = q.pontos * onda), r, Offset(x, y))
        }
    }
    val traco = Stroke(4.2f, cap = StrokeCap.Round, join = StrokeJoin.Round)
    if (q.interrogacao > 0.01f) {
        val cor = branco.copy(alpha = q.interrogacao)
        val p = Path().apply {
            moveTo(52f, -64f)
            cubicTo(52f, -73f, 66f, -73f, 66f, -65f)
            cubicTo(66f, -59f, 59f, -60f, 59f, -54f)
        }
        drawPath(p, cor, style = traco)
        drawCircle(cor, 2.6f, Offset(59f, -47f))
    }
    if (q.exclamacao > 0.01f) {
        val cor = branco.copy(alpha = q.exclamacao)
        drawLine(cor, Offset(59f, -71f), Offset(59f, -55f), strokeWidth = 4.5f, cap = StrokeCap.Round)
        drawCircle(cor, 2.7f, Offset(59f, -47f))
    }
}
