package br.atlas.assistente.relogio

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.gestures.scrollBy
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.BoxWithConstraintsScope
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.ui.unit.Dp
import kotlin.math.cos
import kotlin.math.sin
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.input.rotary.onRotaryScrollEvent
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.wear.compose.material.MaterialTheme
import androidx.wear.compose.material.Text
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

sealed interface Tela {
    data object Parado : Tela
    data object Ouvindo : Tela
    data object Enviando : Tela
    data object Pensando : Tela
    data class Resposta(val texto: String, val humor: String, val ouvido: String) : Tela
    data class Erro(val texto: String) : Tela
    data class Aviso(val texto: String) : Tela
}

/**
 * Abriu (dois toques no botão, a complicação "Atlas" do mostrador ou o ícone do app) → já começa
 * a ouvir, com os 5 protocolos em arco embaixo do rostinho (um toque = confirmação rápida). Para no silêncio ou num toque na tela,
 * manda ao celular, e mostra a resposta em letra grande com o rostinho no humor certo.
 */
class MainActivity : ComponentActivity() {
    private var tela by mutableStateOf<Tela>(Tela.Parado)
    private var nivel by mutableFloatStateOf(0f)
    private lateinit var gravador: Gravador
    private var conversa: Job? = null
    private var prazo: Job? = null
    private var ouvirAoVoltar = true

    private val pedirMicrofone = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (ok) ouvir() else tela = Tela.Erro("Preciso do microfone para ouvir você.")
    }
    private val pedirNotificacao = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        gravador = Gravador(this)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        setContent {
            MaterialTheme {
                TelaRelogio(
                    tela, nivel, ::tocou,
                    abrirProtocolos = { ProtocolosActivity.abrir(this) },
                    // um ícone do arco: para de ouvir (o onStop descarta) e já abre a confirmação
                    escolherProtocolo = { ProtocolosActivity.abrir(this, it.nome) },
                )
            }
        }
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                Eventos.fluxo.collect { chegou(it) }
            }
        }
        lerIntent(intent)
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        ) {
            pedirNotificacao.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        lerIntent(intent)
    }

    /** Veio de uma notificação (aviso ou resposta)? Então mostra; senão, ouve. */
    private fun lerIntent(intent: Intent?) {
        val aviso = intent?.getStringExtra(EXTRA_AVISO)
        val resposta = intent?.getStringExtra(EXTRA_RESPOSTA)
        val humor = intent?.getStringExtra(EXTRA_HUMOR) ?: "neutro"
        when {
            aviso != null -> {
                tela = Tela.Aviso(aviso)
                ouvirAoVoltar = false
            }
            resposta != null -> {
                tela = Tela.Resposta(resposta, humor, "")
                ouvirAoVoltar = false
            }
            else -> ouvirAoVoltar = true
        }
        intent?.removeExtra(EXTRA_AVISO)
        intent?.removeExtra(EXTRA_RESPOSTA)
    }

    override fun onStart() {
        super.onStart()
        Eventos.telaAberta = true
    }

    override fun onResume() {
        super.onResume()
        if (ouvirAoVoltar && tela !is Tela.Enviando && tela !is Tela.Pensando) {
            ouvirAoVoltar = false
            ouvir()
        }
    }

    override fun onStop() {
        super.onStop()
        Eventos.telaAberta = false
        if (tela is Tela.Ouvindo) {
            conversa?.cancel()
            gravador.descartar()
            tela = Tela.Parado
        }
    }

    private fun tocou() {
        when (tela) {
            Tela.Ouvindo -> gravador.terminar()
            Tela.Enviando, Tela.Pensando -> Unit
            else -> ouvir()
        }
    }

    private fun ouvir() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            pedirMicrofone.launch(Manifest.permission.RECORD_AUDIO)
            return
        }
        conversa?.cancel()
        prazo?.cancel()
        conversa = lifecycleScope.launch {
            if (!gravador.comecar()) {
                tela = Tela.Erro("Não consegui usar o microfone.")
                return@launch
            }
            tela = Tela.Ouvindo
            val fala = gravador.esperarFala { nivel = it }
            nivel = 0f
            if (fala == null) {
                tela = Tela.Erro("Não ouvi nada. Toque para falar de novo.")
                return@launch
            }
            tela = Tela.Enviando
            try {
                Celular.enviarAudio(this@MainActivity, fala)
                if (tela == Tela.Enviando) tela = Tela.Pensando
                prazo = lifecycleScope.launch {
                    delay(75_000)
                    if (tela == Tela.Enviando || tela == Tela.Pensando) {
                        tela = Tela.Erro("O celular não respondeu. O app do Atlas está no celular?")
                    }
                }
            } catch (e: ErroPonte) {
                tela = Tela.Erro(e.message ?: "Deu um problema.")
                Pulso.vibrar(this@MainActivity, Pulso.ERRO)
            }
        }
    }

    private fun chegou(e: Evento) {
        when (e) {
            Evento.Recebido -> if (tela == Tela.Enviando) tela = Tela.Pensando
            is Evento.Resposta -> {
                prazo?.cancel()
                tela = Tela.Resposta(e.resposta, e.humor, e.ouvido)
            }
            is Evento.Erro -> {
                prazo?.cancel()
                tela = Tela.Erro(e.texto)
            }
            is Evento.Aviso -> {
                // não atrapalha uma conversa no meio; a notificação fica guardada
                if (tela !is Tela.Ouvindo && tela !is Tela.Enviando && tela !is Tela.Pensando) {
                    tela = Tela.Aviso(e.texto)
                }
            }
            is Evento.Protocolo -> Unit      // a tela de Protocolos cuida
        }
    }

    companion object {
        const val EXTRA_AVISO = "aviso"
        const val EXTRA_RESPOSTA = "resposta"
        const val EXTRA_HUMOR = "humor"
    }
}

// ---------------------------------------------------------------- tela (estilo da ilha)
// Tela redonda, fundo escuro macio, o rostinho no meio e os 5 protocolos em arco na borda de
// baixo. Um toque em qualquer outro lugar fala (ou termina de falar). Quando chega a resposta,
// o arco some, o rostinho encolhe e sobe devagar para dar lugar ao texto; ouvindo, ele balança
// com a voz e um halo rosa bem suave respira atrás dele.

/** Em que telas o arco de protocolos aparece: só com o rostinho sozinho (parado ou ouvindo). */
fun mostraArco(tela: Tela) = tela == Tela.Parado || tela == Tela.Ouvindo

@Composable
fun TelaRelogio(
    tela: Tela,
    nivel: Float,
    tocou: () -> Unit,
    abrirProtocolos: () -> Unit = {},
    escolherProtocolo: (ProtocoloAtlas) -> Unit = {},
) {
    val humor = when (tela) {
        Tela.Parado -> "neutro"
        Tela.Ouvindo -> "ouvindo"
        Tela.Enviando, Tela.Pensando -> "pensando"
        is Tela.Resposta -> tela.humor
        is Tela.Erro -> "triste"
        is Tela.Aviso -> "surpreso"
    }
    val compacto = tela is Tela.Resposta || tela is Tela.Aviso
    val rolagem = rememberScrollState()
    val escopo = rememberCoroutineScope()
    val foco = remember { FocusRequester() }
    val limiteArrasto = with(LocalDensity.current) { 48.dp.toPx() }

    BoxWithConstraints(
        Modifier
            .fillMaxSize()
            .background(Paleta.Fundo)
            // deslizar para a esquerda abre os Protocolos (para a direita o Wear OS já fecha o app)
            .pointerInput(Unit) {
                var total = 0f
                detectHorizontalDragGestures(
                    onDragStart = { total = 0f },
                    onDragEnd = { if (total < -limiteArrasto) abrirProtocolos() },
                ) { _, dx -> total += dx }
            }
            .clickable(
                interactionSource = remember { MutableInteractionSource() },
                indication = null,
                onClick = tocou,
            ),
    ) {
        val lado = minOf(maxWidth, maxHeight)
        // o rostinho fica um tiquinho acima do meio: embaixo dele vem o "ouvindo..." e o arco
        val grande = (lado * 0.44f).coerceAtMost(130.dp)
        val tamRosto by animateDpAsState(
            if (compacto) 62.dp else grande, spring(dampingRatio = 0.75f, stiffness = 220f), label = "tam",
        )
        val topo by animateDpAsState(
            if (compacto) 20.dp else (maxHeight * 0.40f - grande / 2).coerceAtLeast(0.dp),
            spring(dampingRatio = 0.8f, stiffness = 200f), label = "topo",
        )
        val halo by animateFloatAsState(if (tela == Tela.Ouvindo) 1f else 0f, tween(400), label = "halo")
        val voz by animateFloatAsState(nivel.coerceIn(0f, 1f), tween(120), label = "voz")

        Column(
            Modifier
                .fillMaxSize()
                .onRotaryScrollEvent {
                    escopo.launch { rolagem.scrollBy(it.verticalScrollPixels) }
                    true
                }
                .focusRequester(foco)
                .focusable()
                .verticalScroll(rolagem)
                .padding(horizontal = 26.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Spacer(Modifier.height(topo))
            Box(Modifier.size(tamRosto), contentAlignment = Alignment.Center) {
                if (halo > 0.01f) {
                    Canvas(Modifier.fillMaxSize()) {
                        val r = size.minDimension / 2f * (0.72f + 0.30f * voz)
                        drawCircle(Paleta.Rosa.copy(alpha = 0.16f * halo), r * 1.12f)
                        drawCircle(Paleta.Rosa.copy(alpha = 0.10f * halo), r * 1.32f)
                    }
                }
                Rosto(
                    humor, Modifier.fillMaxSize(),
                    ouvindo = tela == Tela.Ouvindo, nivel = nivel,
                )
            }
            Spacer(Modifier.height(6.dp))
            AnimatedContent(
                tela,
                transitionSpec = { fadeIn(tween(320)) togetherWith fadeOut(tween(160)) },
                label = "texto",
            ) { t -> Legenda(t, abrirProtocolos) }
        }
        // os 5 protocolos em arco na borda de baixo (parado ou ouvindo)
        val alfaArco by animateFloatAsState(if (mostraArco(tela)) 1f else 0f, tween(260), label = "arco")
        if (alfaArco > 0.01f) ArcoProtocolos(lado, alfaArco, escolherProtocolo)
    }
    LaunchedEffect(tela) {
        rolagem.animateScrollTo(0)
        foco.requestFocus()
    }
}

/**
 * Os 5 ícones dos protocolos num arco de 140° colado na borda de baixo da tela redonda, longe
 * do rostinho e do "ouvindo...". Cada um tem a área de toque dele; o resto da tela continua
 * sendo "toque para falar".
 */
@Composable
private fun BoxWithConstraintsScope.ArcoProtocolos(
    lado: Dp, alfa: Float, escolher: (ProtocoloAtlas) -> Unit,
) {
    val icone = (lado * 0.185f).coerceAtMost(48.dp)
    val raio = lado / 2 - icone / 2 - lado * 0.035f
    val passo = 140f / (PROTOCOLOS.size - 1)
    PROTOCOLOS.forEachIndexed { i, p ->
        val ang = Math.toRadians((160f - i * passo).toDouble())
        val dx = raio * cos(ang).toFloat()
        val dy = raio * sin(ang).toFloat()
        val toque = remember { MutableInteractionSource() }
        val apertado by toque.collectIsPressedAsState()
        val escala by animateFloatAsState(if (apertado) 0.86f else 1f, spring(dampingRatio = 0.5f), label = "aperto")
        BolaProtocolo(
            p,
            Modifier
                .align(Alignment.Center)
                .offset(dx, dy)
                .size(icone)
                .graphicsLayer { alpha = alfa; scaleX = escala * (0.8f + 0.2f * alfa); scaleY = scaleX }
                .clickable(interactionSource = toque, indication = null, enabled = alfa > 0.5f) { escolher(p) },
        )
    }
}

@Composable
private fun Legenda(tela: Tela, abrirProtocolos: () -> Unit) {
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
        when (tela) {
            Tela.Parado -> Dica("toque para falar")
            Tela.Ouvindo -> Text("ouvindo...", color = Paleta.Rosa, fontSize = 14.sp, fontWeight = FontWeight.Medium)
            Tela.Enviando -> Dica("mandando...")
            Tela.Pensando -> Dica("pensando...")
            is Tela.Erro -> {
                Text(
                    tela.texto, color = Paleta.Texto, fontSize = 14.sp, lineHeight = 19.sp,
                    textAlign = TextAlign.Center,
                )
                Spacer(Modifier.height(6.dp))
                Dica("toque para tentar de novo")
                BotaoAtalhos(abrirProtocolos)
            }
            is Tela.Resposta -> {
                Text(
                    tela.texto, color = Paleta.Texto, fontSize = 17.sp, lineHeight = 23.sp,
                    textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth(),
                )
                if (tela.ouvido.isNotBlank()) {
                    Spacer(Modifier.height(10.dp))
                    Text(
                        tela.ouvido, color = Paleta.Cinza, fontSize = 12.sp, textAlign = TextAlign.Center,
                        modifier = Modifier.clip(RoundedCornerShape(14.dp)).background(Paleta.Cartao)
                            .padding(horizontal = 12.dp, vertical = 6.dp),
                    )
                }
                Spacer(Modifier.height(12.dp))
                Dica("toque para falar")
                BotaoAtalhos(abrirProtocolos)
            }
            is Tela.Aviso -> {
                Text(
                    tela.texto, color = Paleta.Texto, fontSize = 16.sp, lineHeight = 21.sp,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(22.dp))
                        .background(Paleta.Laranja.copy(alpha = 0.14f))
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                )
                Spacer(Modifier.height(12.dp))
                Dica("toque para falar")
                BotaoAtalhos(abrirProtocolos)
            }
        }
    }
}

/** Botãozinho dos Protocolos embaixo do texto (resposta, aviso, erro), quando o arco não aparece. */
@Composable
private fun BotaoAtalhos(abrir: () -> Unit) {
    Spacer(Modifier.height(10.dp))
    Box(
        Modifier.size(34.dp).clip(CircleShape).background(Paleta.Cartao).clickable(onClick = abrir),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(14.dp)) {
            // 4 bolinhas = "atalhos"
            val r = size.minDimension * 0.17f
            for (x in listOf(0.25f, 0.75f)) for (y in listOf(0.25f, 0.75f)) {
                drawCircle(Paleta.Rosa, r, androidx.compose.ui.geometry.Offset(size.width * x, size.height * y))
            }
        }
    }
    Spacer(Modifier.height(36.dp))
}

@Composable
private fun Dica(texto: String) {
    Text(texto, color = Paleta.Cinza, fontSize = 13.sp, textAlign = TextAlign.Center)
}
