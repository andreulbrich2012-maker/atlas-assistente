package br.atlas.assistente.celular

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val vm: AtlasViewModel by viewModels()

    private val lerQr = registerForActivityResult(ScanContract()) { r ->
        r.contents?.let { vm.parearComQr(it) }
    }
    private val pedirMicrofone = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        if (!ok) vm.mostrarErro("Sem o microfone não dá para falar com o Atlas. Libere nas configurações.")
    }
    private val pedirNotificacao = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        vm.ligarAvisos(true)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            TemaAtlas {
                App(
                    vm = vm,
                    lerQr = {
                        lerQr.launch(
                            ScanOptions()
                                .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                                .setPrompt("Aponte para o QR do Atlas na tela do PC")
                                .setBeepEnabled(false)
                                .setOrientationLocked(false)
                        )
                    },
                    temMicrofone = ::temMicrofone,
                    pedirMicrofone = { pedirMicrofone.launch(Manifest.permission.RECORD_AUDIO) },
                    ligarAvisos = ::ligarAvisos,
                )
            }
        }
        // estado do PC (música, próximo evento) a cada 15 s, só com a tela aberta
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                while (true) {
                    vm.atualizarEstado()
                    delay(15_000)
                }
            }
        }
    }

    private fun temMicrofone() = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
        PackageManager.PERMISSION_GRANTED

    private fun ligarAvisos(ligar: Boolean) {
        if (ligar && Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            pedirNotificacao.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            vm.ligarAvisos(ligar)
        }
    }

    override fun onStop() {
        super.onStop()
        vm.pararDeOuvir()
    }
}
