package br.atlas.assistente.relogio

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.compositeOver
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import androidx.wear.compose.material.MaterialTheme
import androidx.wear.compose.material.Text
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** O que a tela de Protocolos está mostrando. */
sealed interface PassoProtocolo {
    data object Lista : PassoProtocolo
    data class Confirmando(val p: ProtocoloAtlas) : PassoProtocolo
    data class Enviando(val p: ProtocoloAtlas) : PassoProtocolo
    data class Feito(val p: ProtocoloAtlas?, val ok: Boolean, val mensagem: String, val humor: String) : PassoProtocolo
}

/**
 * Tela "Protocolos": 5 botões redondos (Cheguei, Sair, Dormir, Festa, Ultron). Um toque pede
 * confirmação rápida (o rostinho cresce e faz a cara do protocolo), o ✓ manda ao celular → PC,
 * e o resultado volta curtinho. Abre pela tela do rostinho (os ícones em arco já abrem na
 * confirmação; deslizar para a esquerda ou o botãozinho abrem a lista) e pelo tile "Atlas".
 */
class ProtocolosActivity : ComponentActivity() {
    private var passo by mutableStateOf<PassoProtocolo>(PassoProtocolo.Lista)
    private var prazo: Job? = null
    private var voltar: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                TelaProtocolos(
                    passo,
                    escolher = { passo = PassoProtocolo.Confirmando(it) },
                    confirmar = ::rodar,
                    cancelar = { passo = PassoProtocolo.Lista },
                )
            }
        }
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                Eventos.fluxo.collect { if (it is Evento.Protocolo) chegou(it) }
            }
        }
        lerIntent(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        lerIntent(intent)
    }

    /** Do tile: já abre na confirmação daquele protocolo. */
    private fun lerIntent(intent: Intent?) {
        val p = protocolo(intent?.getStringExtra(EXTRA_PROTOCOLO)) ?: return
        intent?.removeExtra(EXTRA_PROTOCOLO)
        if (passo !is PassoProtocolo.Enviando) passo = PassoProtocolo.Confirmando(p)
    }

    override fun onStart() {
        super.onStart()
        Eventos.protocolosAberta = true
    }

    override fun onStop() {
        super.onStop()
        Eventos.protocolosAberta = false
    }

    private fun rodar(p: ProtocoloAtlas) {
        passo = PassoProtocolo.Enviando(p)
        voltar?.cancel()
        prazo?.cancel()
        lifecycleScope.launch {
            try {
                enviarProtocolo(this@ProtocolosActivity, p.nome)
                prazo = lifecycleScope.launch {
                    delay(30_000)
                    if (passo is PassoProtocolo.Enviando) {
                        mostrar(PassoProtocolo.Feito(p, false, "O celular não respondeu.", "triste"))
                    }
                }
            } catch (e: ErroPonte) {
                Pulso.vibrar(this@ProtocolosActivity, Pulso.ERRO)
                mostrar(PassoProtocolo.Feito(p, false, e.message ?: "Deu um problema.", "triste"))
            }
        }
    }

    private fun chegou(e: Evento.Protocolo) {
        prazo?.cancel()
        mostrar(PassoProtocolo.Feito(protocolo(e.nome), e.ok, e.mensagem, e.humor))
    }

    /** Mostra o resultado e volta sozinho para a lista depois de uns segundos. */
    private fun mostrar(f: PassoProtocolo.Feito) {
        passo = f
        voltar?.cancel()
        voltar = lifecycleScope.launch {
            delay(if (f.ok) 4_000 else 7_000)
            if (passo == f) passo = PassoProtocolo.Lista
        }
    }

    companion object {
        const val EXTRA_PROTOCOLO = "protocolo"

        fun abrir(contexto: Context, nome: String? = null) {
            contexto.startActivity(
                Intent(contexto, ProtocolosActivity::class.java)
                    .apply { if (nome != null) putExtra(EXTRA_PROTOCOLO, nome) }
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        }
    }
}

// ---------------------------------------------------------------- tela (estilo da ilha)

@Composable
fun TelaProtocolos(
    passo: PassoProtocolo,
    escolher: (ProtocoloAtlas) -> Unit,
    confirmar: (ProtocoloAtlas) -> Unit,
    cancelar: () -> Unit,
) {
    val humor = when (passo) {
        PassoProtocolo.Lista -> "feliz"
        is PassoProtocolo.Confirmando -> passo.p.humor
        is PassoProtocolo.Enviando -> "pensando"
        is PassoProtocolo.Feito -> passo.humor
    }
    val lista = passo is PassoProtocolo.Lista
    BoxWithConstraints(
        Modifier
            .fillMaxSize()
            .background(Paleta.Fundo)
            .clickable(
                enabled = passo is PassoProtocolo.Feito,
                interactionSource = remember { MutableInteractionSource() },
                indication = null,
                onClick = cancelar,
            ),
    ) {
        val lado = minOf(maxWidth, maxHeight)
        // na lista o rostinho fica pequeno lá em cima; na confirmação ele cresce no meio
        val tamRosto by animateDpAsState(
            if (lista) lado * 0.17f else lado * 0.42f,
            spring(dampingRatio = 0.7f, stiffness = 260f), label = "rosto",
        )
        val topoRosto by animateDpAsState(
            if (lista) lado * 0.07f else lado * 0.1f,
            spring(dampingRatio = 0.8f, stiffness = 220f), label = "topo",
        )
        Column(Modifier.fillMaxSize(), horizontalAlignment = Alignment.CenterHorizontally) {
            Spacer(Modifier.height(topoRosto))
            Rosto(humor, Modifier.size(tamRosto))
            AnimatedContent(
                passo,
                transitionSpec = { fadeIn(tween(280)) togetherWith fadeOut(tween(140)) },
                contentKey = { it::class },
                label = "passo",
            ) { p ->
                when (p) {
                    PassoProtocolo.Lista -> Grade(lado, escolher)
                    is PassoProtocolo.Confirmando -> Confirmacao(p.p, lado, { confirmar(p.p) }, cancelar)
                    is PassoProtocolo.Enviando -> Recado(p.p.titulo, "mandando...", Paleta.Cinza)
                    is PassoProtocolo.Feito -> Recado(
                        p.p?.titulo.orEmpty(), p.mensagem,
                        if (p.ok) Paleta.Texto else Paleta.Vermelho,
                    )
                }
            }
        }
    }
}

/** 3 em cima e 2 embaixo: cabe redondinho na tela do Watch7. */
@Composable
private fun Grade(lado: Dp, escolher: (ProtocoloAtlas) -> Unit) {
    val botao = (lado * 0.23f).coerceAtMost(56.dp)
    Column(
        Modifier.fillMaxWidth().padding(top = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(2.dp),
    ) {
        Text("protocolos", color = Paleta.Cinza, fontSize = 11.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(lado * 0.025f)) {
            for (p in PROTOCOLOS.take(3)) BotaoProtocolo(p, botao) { escolher(p) }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(lado * 0.06f)) {
            for (p in PROTOCOLOS.drop(3)) BotaoProtocolo(p, botao) { escolher(p) }
        }
    }
}

@Composable
private fun BotaoProtocolo(p: ProtocoloAtlas, tamanho: Dp, tocar: () -> Unit) {
    val toque = remember { MutableInteractionSource() }
    val apertado by toque.collectIsPressedAsState()
    val escala by animateFloatAsState(if (apertado) 0.88f else 1f, spring(dampingRatio = 0.5f), label = "aperto")
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        BolaProtocolo(
            p,
            Modifier
                .size(tamanho)
                .scale(escala)
                .clickable(interactionSource = toque, indication = null, onClick = tocar),
        )
        Text(
            p.curto, color = Paleta.Texto, fontSize = 11.sp, fontWeight = FontWeight.Medium,
            modifier = Modifier.padding(top = 1.dp),
        )
    }
}

/**
 * O ícone próprio do protocolo dentro de uma bolinha da cor dele (fundo bem clarinho e borda
 * suave): é o "botão" do protocolo na tela principal, na tela de Protocolos e no celular.
 */
@Composable
fun BolaProtocolo(p: ProtocoloAtlas, modifier: Modifier = Modifier) {
    Box(
        modifier
            .clip(CircleShape)
            .background(p.cor.copy(alpha = 0.16f).compositeOver(Paleta.Fundo))
            .border(1.5.dp, p.cor.copy(alpha = 0.45f), CircleShape)
            .semantics { contentDescription = p.titulo },
        contentAlignment = Alignment.Center,
    ) {
        Image(painterResource(p.icone), null, Modifier.fillMaxSize(0.72f))
    }
}

@Composable
private fun Confirmacao(p: ProtocoloAtlas, lado: Dp, sim: () -> Unit, nao: () -> Unit) {
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
        Spacer(Modifier.height(4.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Image(painterResource(p.icone), null, Modifier.size(22.dp))
            Spacer(Modifier.width(5.dp))
            Text(
                "${p.titulo}?", color = Paleta.Texto, fontSize = 16.sp,
                fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center,
            )
        }
        Spacer(Modifier.height(10.dp))
        val b = (lado * 0.22f).coerceAtMost(52.dp)
        Row(horizontalArrangement = Arrangement.spacedBy(lado * 0.08f)) {
            Redondo(b, Paleta.Cartao, Paleta.Cinza, "✕", nao)
            Redondo(b, p.cor, Paleta.Escuro, "✓", sim)
        }
    }
}

@Composable
private fun Redondo(tamanho: Dp, fundo: androidx.compose.ui.graphics.Color,
                    cor: androidx.compose.ui.graphics.Color, simbolo: String, tocar: () -> Unit) {
    Box(
        Modifier.size(tamanho).clip(CircleShape).background(fundo).clickable(onClick = tocar),
        contentAlignment = Alignment.Center,
    ) {
        Text(simbolo, color = cor, fontSize = (tamanho.value * 0.42f).sp, fontWeight = FontWeight.Bold)
    }
}

@Composable
private fun Recado(titulo: String, texto: String, cor: androidx.compose.ui.graphics.Color) {
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 30.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(6.dp))
        if (titulo.isNotBlank()) Text(titulo, color = Paleta.Cinza, fontSize = 12.sp)
        Spacer(Modifier.height(4.dp))
        Text(
            texto, color = cor, fontSize = 15.sp, lineHeight = 20.sp, textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}
