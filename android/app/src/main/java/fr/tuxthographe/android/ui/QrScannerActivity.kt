package fr.tuxthographe.android.ui

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.widget.EditText
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.Result
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import fr.tuxthographe.android.core.QrCrypto
import fr.tuxthographe.android.databinding.ActivityQrScannerBinding
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Scanner QR code 100 % hors-ligne (CameraX + ZXing `QRCodeReader`).
 * Aucune dépendance Google Play Services ni ML Kit réseau.
 */
class QrScannerActivity : AppCompatActivity() {

    private lateinit var binding: ActivityQrScannerBinding
    private val analysisExecutor = Executors.newSingleThreadExecutor()
    private val handled = AtomicBoolean(false)
    private var cameraProvider: ProcessCameraProvider? = null

    private val cameraPermLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            startCamera()
        } else {
            binding.tvScanStatus.text = "Accès caméra refusé — utilise le bouton « Coller un code manuellement »."
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityQrScannerBinding.inflate(layoutInflater)
        setContentView(binding.root)

        val baseTop = binding.scannerOverlay.paddingTop
        val baseBottom = binding.scannerOverlay.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(binding.scannerOverlay) { v, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            v.setPadding(v.paddingLeft, baseTop + bars.top, v.paddingRight, baseBottom + bars.bottom)
            insets
        }

        binding.btnCancelScan.setOnClickListener {
            setResult(RESULT_CANCELED)
            finish()
        }
        binding.btnPasteQrManually.setOnClickListener {
            showManualPasteDialog()
        }

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            cameraPermLauncher.launch(Manifest.permission.CAMERA)
        }
    }

    private fun startCamera() {
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            if (isFinishing || isDestroyed) return@addListener
            try {
                val provider = future.get()
                cameraProvider = provider
                val preview = Preview.Builder().build().also {
                    it.surfaceProvider = binding.previewView.surfaceProvider
                }
                val analysis = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .build()
                    .also {
                        it.setAnalyzer(analysisExecutor, QrFrameAnalyzer { raw ->
                            if (handled.compareAndSet(false, true)) {
                                runOnUiThread {
                                    if (!isFinishing && !isDestroyed) {
                                        onQrDecoded(raw)
                                    }
                                }
                            }
                        })
                    }
                provider.unbindAll()
                provider.bindToLifecycle(this, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
            } catch (_: Exception) {
                if (!isFinishing && !isDestroyed) {
                    binding.tvScanStatus.text = "Caméra indisponible — colle le code manuellement."
                }
            }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun onQrDecoded(raw: String) {
        val trimmed = raw.trim()
        if (!trimmed.startsWith(QrCrypto.QR_PREFIX) && !trimmed.startsWith(QrCrypto.LAN_QR_PREFIX)) {
            handled.set(false)
            binding.tvScanStatus.text = "Code QR non reconnu par Tuxthographe — réessaye."
            return
        }
        UiHelpers.performSuccessFeedback(this)
        setResult(RESULT_OK, Intent().putExtra(EXTRA_QR_CONTENT, trimmed))
        finish()
    }

    private fun showManualPasteDialog() {
        val input = EditText(this).apply {
            hint = "TUX1:... ou TUXLAN1:..."
        }
        MaterialAlertDialogBuilder(this)
            .setTitle("Coller un code de transfert")
            .setMessage("Colle le texte copié depuis la fenêtre de transfert sur ton ordinateur.")
            .setView(input)
            .setPositiveButton("Valider") { _, _ ->
                val text = input.text?.toString()?.trim().orEmpty()
                if (text.startsWith(QrCrypto.QR_PREFIX) || text.startsWith(QrCrypto.LAN_QR_PREFIX)) {
                    setResult(RESULT_OK, Intent().putExtra(EXTRA_QR_CONTENT, text))
                    finish()
                } else {
                    UiHelpers.showToast(this, "Format non reconnu (attendu TUX1:... ou TUXLAN1:...).", longDuration = true)
                }
            }
            .setNegativeButton("Annuler", null)
            .show()
    }

    override fun onDestroy() {
        try {
            cameraProvider?.unbindAll()
        } catch (_: Exception) {
        }
        analysisExecutor.shutdown()
        super.onDestroy()
    }

    private class QrFrameAnalyzer(
        private val onResult: (String) -> Unit,
    ) : ImageAnalysis.Analyzer {
        private val reader = QRCodeReader()
        private val hints = mapOf(DecodeHintType.TRY_HARDER to true)

        override fun analyze(image: ImageProxy) {
            try {
                val plane = image.planes.firstOrNull() ?: return
                val buffer = plane.buffer
                val bytes = ByteArray(buffer.remaining())
                buffer.get(bytes)
                val rowStride = plane.rowStride
                val width = image.width
                val height = image.height
                val source = PlanarYUVLuminanceSource(bytes, rowStride, height, 0, 0, width, height, false)
                val bitmap = BinaryBitmap(HybridBinarizer(source))
                val res: Result = reader.decode(bitmap, hints)
                val text = res.text?.trim().orEmpty()
                if (text.isNotEmpty()) {
                    onResult(text)
                }
            } catch (_: Exception) {
                // Frame without QR code — ignore
            } finally {
                reader.reset()
                image.close()
            }
        }
    }

    companion object {
        const val EXTRA_QR_CONTENT = "extra_qr_content"
    }
}
