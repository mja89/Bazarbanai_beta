package ir.mjahmadi.bazarban.ai.ui.signal

import android.content.ContentValues
import android.content.Intent
import android.graphics.Bitmap
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.Toast
import androidx.core.content.FileProvider
import androidx.fragment.app.Fragment
import ir.mjahmadi.bazarban.ai.databinding.FragmentSignalPreviewBinding
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream

class SignalPreviewFragment : Fragment() {

    private var _binding: FragmentSignalPreviewBinding? = null
    private val binding get() = _binding!!
    private val scope = MainScope()

    override fun onCreateView(
        inflater: LayoutInflater,
        container: ViewGroup?,
        savedInstanceState: Bundle?
    ): View {
        _binding = FragmentSignalPreviewBinding.inflate(inflater, container, false)
        return binding.root
    }

    override fun onViewCreated(view: View, savedInstanceState: Bundle?) {
        super.onViewCreated(view, savedInstanceState)

        binding.btnClose.setOnClickListener {
            requireActivity().supportFragmentManager.popBackStack()
        }

        binding.btnSave.setOnClickListener {
            saveImage()
        }

        binding.btnShare.setOnClickListener {
            shareImage()
        }
    }

    private fun saveImage() {
        scope.launch {
            val bitmap = withContext(Dispatchers.IO) {
                binding.cardView.toBitmap()
            }
            val ok = withContext(Dispatchers.IO) {
                saveToStorage(bitmap)
            }
            if (isAdded) {
                Toast.makeText(
                    requireContext(),
                    if (ok) "\u062a\u0635\u0648\u06cc\u0631 \u062f\u0631 \u062d\u0627\u0641\u0638\u0647 \u062f\u0627\u062e\u0644\u06cc \u0630\u062e\u06cc\u0631\u0647 \u0634\u062f"
                    else "\u062e\u0637\u0627 \u062f\u0631 \u0630\u062e\u06cc\u0631\u0647",
                    Toast.LENGTH_SHORT
                ).show()
            }
        }
    }

    private fun saveToStorage(bitmap: Bitmap): Boolean {
        return try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                val values = ContentValues().apply {
                    put(MediaStore.Images.Media.DISPLAY_NAME, "signal_card_${System.currentTimeMillis()}.png")
                    put(MediaStore.Images.Media.MIME_TYPE, "image/png")
                    put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/BazarBan")
                }
                val resolver = requireContext().contentResolver
                val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
                uri?.let {
                    resolver.openOutputStream(it)?.use { stream ->
                        bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream)
                    }
                    true
                } ?: false
            } else {
                @Suppress("DEPRECATION")
                val dir = File(
                    Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_PICTURES),
                    "BazarBan"
                )
                dir.mkdirs()
                val file = File(dir, "signal_card_${System.currentTimeMillis()}.png")
                FileOutputStream(file).use { stream ->
                    bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream)
                }
                true
            }
        } catch (_: Exception) {
            false
        }
    }

    private fun shareImage() {
        scope.launch {
            val bitmap = withContext(Dispatchers.IO) {
                binding.cardView.toBitmap()
            }
            val uri = withContext(Dispatchers.IO) {
                saveToCache(bitmap)
            }
            if (isAdded && uri != null) {
                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = "image/png"
                    putExtra(Intent.EXTRA_STREAM, uri)
                    putExtra(Intent.EXTRA_TEXT, "\u0633\u06cc\u06af\u0646\u0627\u0644 ${binding.cardView.data.symbol} \u2014 \u0628\u0627\u0632\u0627\u0631\u0628\u0627\u0646")
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                startActivity(Intent.createChooser(intent, "\u0627\u0634\u062a\u0631\u0627\u06a9\u200c\u06af\u0630\u0627\u0631\u06cc \u06a9\u0627\u0631\u062a \u0633\u06cc\u06af\u0646\u0627\u0644"))
            } else if (isAdded) {
                Toast.makeText(requireContext(), "\u062e\u0637\u0627 \u062f\u0631 \u0633\u0627\u062e\u062a\u0646 \u062a\u0635\u0648\u06cc\u0631", Toast.LENGTH_SHORT).show()
            }
        }
    }

    private fun saveToCache(bitmap: Bitmap): android.net.Uri? {
        return try {
            val dir = File(requireContext().cacheDir, "share").apply { mkdirs() }
            val file = File(dir, "signal_card_${System.currentTimeMillis()}.png")
            FileOutputStream(file).use { stream ->
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream)
            }
            FileProvider.getUriForFile(
                requireContext(),
                "${requireContext().packageName}.fileprovider",
                file
            )
        } catch (_: Exception) {
            null
        }
    }

    override fun onDestroyView() {
        super.onDestroyView()
        _binding = null
    }
}
