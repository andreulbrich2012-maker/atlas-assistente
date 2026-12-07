package br.atlas.assistente.celular

// As telas do app do celular, no estilo da ilha do Atlas no PC: fundo escuro macio, cartões
// bem redondos, cinzas suaves, a pílula clara para o que está selecionado e o rostinho de
// gotinha no centro. Nada de neon, grade ou letra de computador: espaço, calma e animação suave.

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.Crossfade
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.platform.LocalContext
import androidx.annotation.DrawableRes
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val Redondo = RoundedCornerShape(24.dp)
private val RedondoMedio = RoundedCornerShape(18.dp)

@Composable
fun TemaAtlas(conteudo: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Paleta.Claro,
            onPrimary = Paleta.Escuro,
            secondary = Paleta.Rosa,
            background = Paleta.Fundo,
            onBackground = Paleta.Texto,
            surface = Paleta.Cartao,
            onSurface = Paleta.Texto,
            surfaceContainerHigh = Paleta.Cartao,
        ),
        content = conteudo,
    )
}

@Composable
fun App(
    vm: AtlasViewModel,
    lerQr: () -> Unit,
    temMicrofone: () -> Boolean,
    pedirMicrofone: () -> Unit,
    ligarAvisos: (Boolean) -> Unit,
) {
    val tela by vm.tela.collectAsState()
    Box(
        Modifier
            .fillMaxSize()
            .background(Paleta.Fundo)
            .safeDrawingPadding()
    ) {
        Crossfade(tela.pareado, animationSpec = tween(450), label = "pareado") { pareado ->
            if (!pareado) {
                TelaParear(tela, lerQr, vm::parearManual)
            } else {
                TelaPrincipal(tela, vm, temMicrofone, pedirMicrofone, ligarAvisos)
            }
        }
    }
}

// ---------------------------------------------------------------- peças
/** Afunda um tiquinho quando aperta: o toque fica macio. */
@Composable
private fun Modifier.apertavel(habilitado: Boolean = true, aoTocar: () -> Unit): Modifier {
    val toque = remember { MutableInteractionSource() }
    val apertado by toque.collectIsPressedAsState()
    val escala by animateFloatAsState(if (apertado) 0.95f else 1f, spring(dampingRatio = 0.55f), label = "aperto")
    return this
        .scale(escala)
        .clickable(interactionSource = toque, indication = null, enabled = habilitado, onClick = aoTocar)
}

/** Botão em pílula. Clara = a ação principal (como a aba selecionada da ilha). */
@Composable
private fun Pilula(
    texto: String,
    modifier: Modifier = Modifier,
    clara: Boolean = true,
    habilitado: Boolean = true,
    pequena: Boolean = false,
    aoTocar: () -> Unit,
) {
    val fundo by animateColorAsState(
        when {
            !habilitado -> Paleta.CartaoAlto
            clara -> Paleta.Claro
            else -> Paleta.CartaoAlto
        },
        tween(250), label = "pilula",
    )
    val cor = when {
        !habilitado -> Paleta.Apagado
        clara -> Paleta.Escuro
        else -> Paleta.Texto
    }
    Box(
        modifier
            .apertavel(habilitado, aoTocar)
            .clip(CircleShape)
            .background(fundo)
            .padding(
                if (pequena) PaddingValues(horizontal = 16.dp, vertical = 9.dp)
                else PaddingValues(horizontal = 24.dp, vertical = 15.dp)
            ),
        contentAlignment = Alignment.Center,
    ) {
        Text(texto, color = cor, fontSize = if (pequena) 14.sp else 16.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun Campo(
    valor: String,
    mudar: (String) -> Unit,
    rotulo: String,
    teclado: KeyboardType,
) {
    Column(Modifier.fillMaxWidth().padding(vertical = 6.dp)) {
        Text(rotulo, color = Paleta.Cinza, fontSize = 13.sp, modifier = Modifier.padding(start = 6.dp, bottom = 6.dp))
        BasicTextField(
            value = valor,
            onValueChange = mudar,
            singleLine = true,
            textStyle = TextStyle(color = Paleta.Texto, fontSize = 17.sp),
            cursorBrush = SolidColor(Paleta.Rosa),
            keyboardOptions = KeyboardOptions(keyboardType = teclado),
            modifier = Modifier
                .fillMaxWidth()
                .clip(RedondoMedio)
                .background(Paleta.Cartao)
                .border(1.dp, Paleta.Borda, RedondoMedio)
                .padding(horizontal = 18.dp, vertical = 15.dp),
        )
    }
}

@Composable
private fun Bolinha(cor: Color, tamanho: Dp = 8.dp) {
    val c by animateColorAsState(cor, tween(400), label = "bolinha")
    Box(Modifier.size(tamanho).clip(CircleShape).background(c))
}

// ---------------------------------------------------------------- pareamento
@Composable
private fun TelaParear(
    tela: TelaEstado,
    lerQr: () -> Unit,
    parearManual: (String, String, String) -> Unit,
) {
    var codigo by rememberSaveable { mutableStateOf("") }
    var lan by rememberSaveable { mutableStateOf("") }
    var tailscale by rememberSaveable { mutableStateOf("") }

    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .imePadding()
            .padding(horizontal = 28.dp, vertical = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(12.dp))
        Rosto(
            when {
                tela.pareando -> "pensando"
                tela.erro != null -> "confuso"
                else -> "feliz"
            },
            Modifier.size(180.dp),
        )
        Spacer(Modifier.height(20.dp))
        Text(
            "Oi! Vamos ligar o celular ao Atlas",
            fontSize = 24.sp, fontWeight = FontWeight.SemiBold, color = Paleta.Texto,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(10.dp))
        Text(
            "No PC, abra o pareamento do Atlas e aponte a câmera para o QR que aparecer.",
            color = Paleta.Cinza, fontSize = 15.sp, lineHeight = 22.sp, textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(28.dp))
        Pilula("Ler o QR do PC", Modifier.fillMaxWidth(), habilitado = !tela.pareando, aoTocar = lerQr)

        Spacer(Modifier.height(32.dp))
        Text("ou digite", color = Paleta.Apagado, fontSize = 13.sp)
        Spacer(Modifier.height(12.dp))
        Campo(codigo, { codigo = it.filter(Char::isDigit).take(8) }, "Código que aparece no PC", KeyboardType.Number)
        Campo(lan, { lan = it }, "Endereço do PC em casa", KeyboardType.Uri)
        Campo(tailscale, { tailscale = it }, "Endereço do Tailscale (fora de casa)", KeyboardType.Uri)
        Spacer(Modifier.height(16.dp))
        Pilula(
            if (tela.pareando) "Falando com o PC..." else "Parear",
            Modifier.fillMaxWidth(), clara = false, habilitado = !tela.pareando,
        ) { parearManual(codigo, lan, tailscale) }

        AnimatedVisibility(tela.erro != null, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
            Text(
                tela.erro.orEmpty(), color = Paleta.Vermelho, fontSize = 15.sp, textAlign = TextAlign.Center,
                modifier = Modifier.padding(top = 18.dp),
            )
        }
    }
}

// ---------------------------------------------------------------- principal
private enum class Aba(val nome: String) { CONVERSA("Conversa"), PROTOCOLOS("Protocolos"), SESSOES("Sessões") }

@Composable
private fun TelaPrincipal(
    tela: TelaEstado,
    vm: AtlasViewModel,
    temMicrofone: () -> Boolean,
    pedirMicrofone: () -> Unit,
    ligarAvisos: (Boolean) -> Unit,
) {
    var ajustes by remember { mutableStateOf(false) }
    var aba by rememberSaveable { mutableStateOf(Aba.CONVERSA) }

    Column(Modifier.fillMaxSize().imePadding().padding(horizontal = 20.dp)) {
        // topo: nome, conexão e ajustes
        Row(Modifier.fillMaxWidth().padding(top = 14.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Atlas", color = Paleta.Texto, fontSize = 26.sp, fontWeight = FontWeight.SemiBold)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Bolinha(if (tela.conectado) Paleta.Verde else Paleta.Apagado)
                    Spacer(Modifier.width(7.dp))
                    Text(tela.conexao, color = Paleta.Cinza, fontSize = 13.sp)
                }
            }
            Pilula("Ajustes", clara = false, pequena = true) { ajustes = true }
        }
        Spacer(Modifier.height(18.dp))
        Abas(aba) { aba = it }
        Spacer(Modifier.height(14.dp))

        AnimatedContent(
            aba,
            transitionSpec = { fadeIn(tween(260)) togetherWith fadeOut(tween(180)) },
            modifier = Modifier.weight(1f),
            label = "aba",
        ) { a ->
            when (a) {
                Aba.CONVERSA -> Conversa(tela, vm, temMicrofone, pedirMicrofone)
                Aba.PROTOCOLOS -> Protocolos(tela, vm)
                Aba.SESSOES -> Sessoes(tela.sessoes, vm)
            }
        }
    }

    if (ajustes) {
        Ajustes(tela, ligarAvisos, vm::esquecerPareamento) { ajustes = false }
    }
}

/** As abas em pílula, iguais às da central da ilha: a escolhida fica clara. */
@Composable
private fun Abas(atual: Aba, mudar: (Aba) -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(CircleShape).background(Paleta.Cartao).padding(4.dp),
    ) {
        for (a in Aba.entries) {
            val sel = a == atual
            val fundo by animateColorAsState(if (sel) Paleta.Claro else Color.Transparent, tween(280), label = "aba")
            val cor by animateColorAsState(if (sel) Paleta.Escuro else Paleta.Cinza, tween(280), label = "abaTexto")
            Box(
                Modifier
                    .weight(1f)
                    .clip(CircleShape)
                    .background(fundo)
                    .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { mudar(a) }
                    .padding(vertical = 11.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(a.nome, color = cor, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
            }
        }
    }
}

// ---------------------------------------------------------------- aba Conversa
@Composable
private fun Conversa(
    tela: TelaEstado,
    vm: AtlasViewModel,
    temMicrofone: () -> Boolean,
    pedirMicrofone: () -> Unit,
) {
    var texto by rememberSaveable { mutableStateOf("") }
    val rolagem = rememberScrollState()
    LaunchedEffect(tela.resposta) { rolagem.animateScrollTo(0) }

    Column(Modifier.fillMaxSize()) {
        AnimatedVisibility(tela.aviso != null, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
            Row(
                Modifier.fillMaxWidth().padding(bottom = 10.dp)
                    .clip(RedondoMedio).background(Paleta.Laranja.copy(alpha = 0.13f))
                    .padding(start = 18.dp, end = 8.dp, top = 8.dp, bottom = 8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("⏰  " + tela.aviso.orEmpty(), color = Paleta.Texto, fontSize = 15.sp, modifier = Modifier.weight(1f))
                Pilula("OK", pequena = true, aoTocar = vm::fecharAviso)
            }
        }

        Rosto(
            tela.humor,
            Modifier.fillMaxWidth().height(180.dp),
            falando = tela.fase == Fase.FALANDO,
            ouvindo = tela.fase == Fase.OUVINDO,
        )
        Crossfade(tela.fase, animationSpec = tween(300), label = "fase", modifier = Modifier.fillMaxWidth()) { f ->
            Text(
                when (f) {
                    Fase.OUVINDO -> "estou ouvindo..."
                    Fase.PENSANDO -> "pensando..."
                    Fase.FALANDO -> "falando..."
                    Fase.PARADO -> " "
                },
                color = Paleta.Cinza, fontSize = 14.sp, textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp),
            )
        }

        // a conversa
        Column(
            Modifier.weight(1f).fillMaxWidth()
                .clip(Redondo).background(Paleta.Cartao)
                .verticalScroll(rolagem).padding(22.dp),
        ) {
            if (tela.ouvido.isNotBlank()) {
                Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.CenterEnd) {
                    Text(
                        tela.ouvido, color = Paleta.Texto, fontSize = 15.sp, lineHeight = 21.sp,
                        modifier = Modifier
                            .clip(RoundedCornerShape(18.dp, 18.dp, 6.dp, 18.dp))
                            .background(Paleta.CartaoAlto)
                            .padding(horizontal = 14.dp, vertical = 10.dp),
                    )
                }
                Spacer(Modifier.height(16.dp))
            }
            AnimatedContent(
                tela.resposta,
                transitionSpec = { fadeIn(tween(350)) togetherWith fadeOut(tween(150)) },
                label = "resposta",
            ) { r ->
                if (r.isNotBlank()) {
                    Text(r, color = Paleta.Texto, fontSize = 20.sp, lineHeight = 29.sp)
                } else if (tela.erro == null) {
                    Text(
                        "Segure a bolinha do microfone e fale comigo, ou escreva aqui embaixo.",
                        color = Paleta.Cinza, fontSize = 17.sp, lineHeight = 25.sp,
                    )
                }
            }
            tela.erro?.let {
                Spacer(Modifier.height(12.dp))
                Text(it, color = Paleta.Vermelho, fontSize = 15.sp, lineHeight = 21.sp)
            }
            if (tela.fase == Fase.FALANDO) {
                Spacer(Modifier.height(14.dp))
                Pilula("Parar a voz", clara = false, pequena = true, aoTocar = vm::calar)
            }
        }

        // o que está rolando no PC
        tela.estado?.let { e ->
            val coisas = listOfNotNull(e.tocando?.let { "♪  $it" }, e.proximoEvento?.let { "◷  $it" })
            if (coisas.isNotEmpty()) {
                Column(Modifier.fillMaxWidth().padding(top = 10.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    for (c in coisas) {
                        Text(
                            c, color = Paleta.Cinza, fontSize = 13.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.clip(CircleShape).background(Paleta.Cartao)
                                .padding(horizontal = 14.dp, vertical = 7.dp),
                        )
                    }
                }
            }
        }

        // escrever ou segurar para falar
        Row(
            Modifier.fillMaxWidth().padding(top = 12.dp, bottom = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            val mandar = {
                vm.mandarTexto(texto)
                texto = ""
            }
            Row(
                Modifier.weight(1f).height(60.dp).clip(CircleShape).background(Paleta.Cartao)
                    .padding(start = 22.dp, end = 7.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(Modifier.weight(1f)) {
                    if (texto.isEmpty()) Text("Escrever para o Atlas", color = Paleta.Apagado, fontSize = 16.sp)
                    BasicTextField(
                        value = texto,
                        onValueChange = { texto = it },
                        singleLine = true,
                        textStyle = TextStyle(color = Paleta.Texto, fontSize = 16.sp),
                        cursorBrush = SolidColor(Paleta.Rosa),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = { mandar() }),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                AnimatedVisibility(texto.isNotBlank(), enter = fadeIn(), exit = fadeOut()) {
                    BotaoEnviar(tela.fase != Fase.PENSANDO) { mandar() }
                }
            }
            Spacer(Modifier.width(12.dp))
            BotaoFalar(
                ouvindo = tela.fase == Fase.OUVINDO,
                habilitado = tela.fase != Fase.PENSANDO,
                aoApertar = { if (temMicrofone()) vm.comecarAOuvir() else pedirMicrofone() },
                aoSoltar = vm::pararDeOuvir,
            )
        }
    }
}

@Composable
private fun BotaoEnviar(habilitado: Boolean, aoTocar: () -> Unit) {
    Box(
        Modifier.size(46.dp).apertavel(habilitado, aoTocar).clip(CircleShape)
            .background(if (habilitado) Paleta.Claro else Paleta.CartaoAlto),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(18.dp)) {
            val w = size.width
            val cor = if (habilitado) Paleta.Escuro else Paleta.Apagado
            val traco = Stroke(w * 0.14f, cap = StrokeCap.Round, join = StrokeJoin.Round)
            drawLine(cor, Offset(w / 2, w * 0.9f), Offset(w / 2, w * 0.12f), strokeWidth = traco.width, cap = StrokeCap.Round)
            val ponta = Path().apply {
                moveTo(w * 0.15f, w * 0.45f); lineTo(w / 2, w * 0.1f); lineTo(w * 0.85f, w * 0.45f)
            }
            drawPath(ponta, cor, style = traco)
        }
    }
}

/** Bolinha do microfone: segura para falar, solta para mandar. Ouvindo, fica rosa e respira. */
@Composable
private fun BotaoFalar(ouvindo: Boolean, habilitado: Boolean, aoApertar: () -> Unit, aoSoltar: () -> Unit) {
    val apertar by rememberUpdatedState(aoApertar)
    val soltar by rememberUpdatedState(aoSoltar)
    val podeApertar by rememberUpdatedState(habilitado)
    val fundo by animateColorAsState(
        when {
            ouvindo -> Paleta.Rosa
            habilitado -> Paleta.Claro
            else -> Paleta.CartaoAlto
        },
        tween(250), label = "mic",
    )
    val tamanho by animateDpAsState(if (ouvindo) 68.dp else 60.dp, spring(dampingRatio = 0.5f), label = "micTam")
    val respira = rememberInfiniteTransition(label = "respira")
    val halo by respira.animateFloat(1f, 1.35f, infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "halo")

    Box(Modifier.size(84.dp), contentAlignment = Alignment.Center) {
        if (ouvindo) {
            Box(Modifier.size(tamanho).scale(halo).clip(CircleShape).background(Paleta.Rosa.copy(alpha = 0.22f)))
        }
        Box(
            Modifier
                .size(tamanho)
                .clip(CircleShape)
                .background(fundo)
                .pointerInput(Unit) {
                    detectTapGestures(onPress = {
                        if (podeApertar) {
                            apertar()
                            tryAwaitRelease()
                            soltar()
                        }
                    })
                },
            contentAlignment = Alignment.Center,
        ) {
            Canvas(Modifier.size(24.dp)) {
                val w = size.width
                val cor = if (habilitado || ouvindo) Paleta.Escuro else Paleta.Apagado
                drawRoundRect(cor, topLeft = Offset(w * 0.32f, 0f), size = Size(w * 0.36f, w * 0.62f),
                    cornerRadius = CornerRadius(w * 0.18f))
                val traco = Stroke(w * 0.09f, cap = StrokeCap.Round)
                drawArc(cor, 0f, 180f, false, topLeft = Offset(w * 0.18f, w * 0.18f),
                    size = Size(w * 0.64f, w * 0.6f), style = traco)
                drawLine(cor, Offset(w / 2, w * 0.79f), Offset(w / 2, w * 0.95f), strokeWidth = traco.width, cap = StrokeCap.Round)
            }
        }
    }
}

// ---------------------------------------------------------------- aba Protocolos
/** Um protocolo na tela, com o ícone próprio (o mesmo do relógio: celular/android/comum). */
data class ItemProtocolo(
    val nome: String,
    val titulo: String,
    @DrawableRes val icone: Int,
    val cor: Color,
    val descricao: String,
)

/** Os mesmos 5 do relógio e do PC (celular/protocolos.py). */
val ITENS_PROTOCOLOS = listOf(
    ItemProtocolo("cheguei", "Cheguei em casa", R.drawable.ic_protocolo_cheguei, Color(0xFF8CDCA0),
        "Animação da chegada e a música no PC."),
    ItemProtocolo("sair", "Sair de casa", R.drawable.ic_protocolo_sair, Color(0xFFFFB040),
        "Pausa a música, apaga a tela e espera 3 palmas."),
    ItemProtocolo("dormir", "Dormir", R.drawable.ic_protocolo_dormir, Color(0xFFAAB4FF),
        "Pausa música e TV, boa noite e bloqueia o PC."),
    ItemProtocolo("festa", "Modo festa", R.drawable.ic_protocolo_festa, Color(0xFFFFB6D5),
        "Liga o modo festa no PC."),
    ItemProtocolo("ultron", "Modo Ultron", R.drawable.ic_protocolo_ultron, Color(0xFFFF8A8A),
        "Modo estudo: Atlas vermelho e flashcards."),
)

@Composable
private fun Protocolos(tela: TelaEstado, vm: AtlasViewModel) =
    ListaProtocolos(tela.protocolos, tela.humor, vm::rodarProtocolo, vm::fecharResultadoProtocolo)

/** A aba Protocolos sem o ViewModel (dá para tirar print no teste). */
@Composable
fun ListaProtocolos(p: ProtocolosEstado, humor: String, rodar: (String) -> Unit, fecharResultado: () -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        Rosto(humor, Modifier.fillMaxWidth().height(120.dp))
        val r = p.resultado
        Text(
            when {
                p.rodando != null -> "mandando para o PC..."
                r != null -> r.mensagem.ifBlank { if (r.ok) "Feito!" else "Não deu certo." }
                else -> "Um toque e o Atlas faz."
            },
            color = if (r != null && !r.ok) Paleta.Vermelho else Paleta.Cinza,
            fontSize = 15.sp, textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(bottom = 14.dp)
                .clickable(enabled = r != null, onClick = fecharResultado),
        )
        for (item in ITENS_PROTOCOLOS) {
            val rodando = p.rodando == item.nome
            Row(
                Modifier.fillMaxWidth().padding(bottom = 10.dp).clip(Redondo).background(Paleta.Cartao)
                    .clickable(enabled = p.rodando == null) { rodar(item.nome) }
                    .padding(14.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    Modifier.size(52.dp).clip(CircleShape)
                        .background(item.cor.copy(alpha = if (rodando) 0.40f else 0.16f))
                        .border(1.5.dp, item.cor.copy(alpha = 0.45f), CircleShape),
                    contentAlignment = Alignment.Center,
                ) { Image(painterResource(item.icone), null, Modifier.size(40.dp)) }
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(item.titulo, color = Paleta.Texto, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
                    Text(item.descricao, color = Paleta.Cinza, fontSize = 13.sp, lineHeight = 18.sp)
                }
            }
        }
    }
}

// ---------------------------------------------------------------- aba Sessões
@Composable
private fun Sessoes(s: SessoesEstado, vm: AtlasViewModel) {
    LaunchedEffect(Unit) { vm.carregarSessoes() }
    val desligadas = s.lista.count { !it.remote }
    val ligandoTodas = "todas" in s.ligando

    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Sessões do Claude", color = Paleta.Texto, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                Text(
                    when {
                        s.lista.isEmpty() -> "no PC"
                        desligadas == 0 -> "todas com o Remote Control ligado"
                        else -> "$desligadas sem o Remote Control"
                    },
                    color = Paleta.Cinza, fontSize = 13.sp,
                )
            }
            Pilula(if (s.carregando) "..." else "Atualizar", clara = false, pequena = true,
                habilitado = !s.carregando, aoTocar = vm::carregarSessoes)
        }
        Spacer(Modifier.height(12.dp))
        AnimatedVisibility(desligadas > 0 || ligandoTodas, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
            Pilula(
                if (ligandoTodas) "Ligando em todas..." else "Ligar o Remote Control em todas",
                Modifier.fillMaxWidth().padding(bottom = 12.dp),
                habilitado = !ligandoTodas,
            ) { vm.ligarRemote("todas") }
        }
        AnimatedVisibility(s.recado != null, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
            Text(
                s.recado.orEmpty(), color = Paleta.Texto, fontSize = 14.sp,
                modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp)
                    .clip(RedondoMedio).background(Paleta.Verde.copy(alpha = 0.12f))
                    .clickable(onClick = vm::fecharRecadoSessoes)
                    .padding(horizontal = 18.dp, vertical = 12.dp),
            )
        }

        when {
            s.erro != null && s.lista.isEmpty() -> Vazio("confuso", s.erro) {
                Pilula("Tentar de novo", clara = false, pequena = true, aoTocar = vm::carregarSessoes)
            }
            s.lista.isEmpty() && (s.carregando || !s.carregouUmaVez) -> Vazio("pensando", "Procurando as sessões no PC...")
            s.lista.isEmpty() -> Vazio("dormindo", "Nenhuma sessão do Claude aberta no PC.")
            else -> {
                s.erro?.let {
                    Text(it, color = Paleta.Vermelho, fontSize = 14.sp, modifier = Modifier.padding(bottom = 10.dp, start = 6.dp))
                }
                LazyColumn(
                    Modifier.fillMaxSize(),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    contentPadding = PaddingValues(bottom = 20.dp),
                ) {
                    items(s.lista, key = { it.titulo }) { sessao ->
                        CartaoSessao(sessao, sessao.titulo in s.ligando || (ligandoTodas && !sessao.remote)) {
                            vm.ligarRemote(sessao.titulo)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun Vazio(humor: String, texto: String, extra: @Composable () -> Unit = {}) {
    Column(
        Modifier.fillMaxSize().padding(bottom = 40.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Rosto(humor, Modifier.size(120.dp))
        Spacer(Modifier.height(14.dp))
        Text(texto, color = Paleta.Cinza, fontSize = 15.sp, textAlign = TextAlign.Center, lineHeight = 22.sp)
        Spacer(Modifier.height(14.dp))
        extra()
    }
}

@Composable
private fun CartaoSessao(sessao: SessaoClaude, ligando: Boolean, ligar: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 76.dp).clip(Redondo).background(Paleta.Cartao)
            .padding(start = 20.dp, end = 14.dp, top = 14.dp, bottom = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(
                sessao.titulo, color = Paleta.Texto, fontSize = 16.sp, fontWeight = FontWeight.Medium,
                maxLines = 2, overflow = TextOverflow.Ellipsis, lineHeight = 21.sp,
            )
            Spacer(Modifier.height(4.dp))
            Text(AtlasApi.haQuantoTempo(sessao.atividadeMs), color = Paleta.Cinza, fontSize = 13.sp)
        }
        Spacer(Modifier.width(10.dp))
        Crossfade(
            when {
                sessao.remote -> 0
                ligando -> 1
                else -> 2
            },
            animationSpec = tween(300), label = "remote",
        ) { e ->
            when (e) {
                0 -> Row(
                    Modifier.clip(CircleShape).background(Paleta.Verde.copy(alpha = 0.13f))
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Bolinha(Paleta.Verde, 7.dp)
                    Spacer(Modifier.width(7.dp))
                    Text("Remote ligado", color = Paleta.Verde, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                }
                1 -> Text("ligando...", color = Paleta.Cinza, fontSize = 13.sp,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp))
                else -> Pilula("Ligar", pequena = true, aoTocar = ligar)
            }
        }
    }
}

// ---------------------------------------------------------------- ajustes
/** "Notificações no PC": diz se o acesso está dado e leva à tela do sistema para dar/tirar. */
@Composable
private fun NotificacoesNoPc() {
    val contexto = LocalContext.current
    // relê ao voltar da tela do sistema (o diálogo recompõe quando o app volta)
    var ligado by remember { mutableStateOf(LeitorNotificacoes.temAcesso(contexto)) }
    LaunchedEffect(Unit) {
        while (true) {
            kotlinx.coroutines.delay(1_000)
            ligado = LeitorNotificacoes.temAcesso(contexto)
        }
    }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text("Notificações no PC", color = Paleta.Texto, fontSize = 15.sp)
        Text(
            if (ligado) {
                "Ligado. As notificações novas vão para o PC (só as últimas, na memória) e o Atlas só lê quando você perguntar. Banco, senhas e códigos vão sem conteúdo."
            } else {
                "Deixa o Atlas responder \"quem me mandou mensagem?\". Ele nunca lê sozinho; banco, senhas e códigos vão sem conteúdo."
            },
            color = Paleta.Cinza, fontSize = 13.sp, lineHeight = 18.sp,
        )
        Pilula(
            if (ligado) "Acesso dado (mudar)" else "Dar acesso às notificações",
            clara = !ligado, pequena = true,
        ) { LeitorNotificacoes.abrirAjustes(contexto) }
    }
}

@Composable
private fun Ajustes(
    tela: TelaEstado,
    ligarAvisos: (Boolean) -> Unit,
    esquecer: () -> Unit,
    fechar: () -> Unit,
) {
    var confirmar by remember { mutableStateOf(false) }
    AlertDialog(
        onDismissRequest = fechar,
        containerColor = Paleta.Cartao,
        shape = RoundedCornerShape(28.dp),
        title = { Text("Ajustes", color = Paleta.Texto, fontWeight = FontWeight.SemiBold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Avisos em segundo plano", color = Paleta.Texto, fontSize = 15.sp)
                        Spacer(Modifier.height(2.dp))
                        Text(
                            "Alarmes e lembretes do PC chegam mesmo com o app fechado (e vibram no relógio). Gasta um pouco de bateria.",
                            color = Paleta.Cinza, fontSize = 13.sp, lineHeight = 18.sp,
                        )
                    }
                    Spacer(Modifier.width(10.dp))
                    Switch(
                        checked = tela.avisosLigados,
                        onCheckedChange = ligarAvisos,
                        colors = SwitchDefaults.colors(
                            checkedTrackColor = Paleta.Claro, checkedThumbColor = Paleta.Escuro,
                            uncheckedTrackColor = Paleta.CartaoAlto, uncheckedThumbColor = Paleta.Cinza,
                            uncheckedBorderColor = Color.Transparent,
                        ),
                    )
                }
                NotificacoesNoPc()
                Column(
                    Modifier.fillMaxWidth().clip(RedondoMedio).background(Paleta.Fundo).padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Text("PC em casa: ${tela.lan ?: "—"}", color = Paleta.Cinza, fontSize = 13.sp)
                    Text("PC pelo Tailscale: ${tela.tailscale ?: "—"}", color = Paleta.Cinza, fontSize = 13.sp)
                }
                AnimatedContent(confirmar, label = "confirmar") { c ->
                    if (!c) {
                        Pilula("Parear de novo", clara = false, pequena = true) { confirmar = true }
                    } else {
                        Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                            Text("Tem certeza? O celular vai esquecer o PC.", color = Paleta.Texto, fontSize = 14.sp)
                            Pilula("Sim, parear de novo", pequena = true) {
                                esquecer()
                                fechar()
                            }
                        }
                    }
                }
            }
        },
        confirmButton = { Pilula("Fechar", clara = false, pequena = true, aoTocar = fechar) },
    )
}
