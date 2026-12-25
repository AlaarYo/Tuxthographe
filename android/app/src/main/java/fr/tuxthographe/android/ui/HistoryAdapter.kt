package fr.tuxthographe.android.ui

import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.RecyclerView
import fr.tuxthographe.android.core.HistoryEntry
import fr.tuxthographe.android.databinding.ItemHistoryBinding

class HistoryAdapter(
    private val onCopyClick: (String) -> Unit,
) : RecyclerView.Adapter<HistoryAdapter.ViewHolder>() {

    private val items = mutableListOf<HistoryEntry>()

    fun submitList(newItems: List<HistoryEntry>) {
        items.clear()
        items.addAll(newItems)
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): ViewHolder {
        val binding = ItemHistoryBinding.inflate(LayoutInflater.from(parent.context), parent, false)
        return ViewHolder(binding)
    }

    override fun onBindViewHolder(holder: ViewHolder, position: Int) {
        holder.bind(items[position])
    }

    override fun getItemCount(): Int = items.size

    inner class ViewHolder(private val binding: ItemHistoryBinding) : RecyclerView.ViewHolder(binding.root) {
        fun bind(entry: HistoryEntry) {
            val modeTag = if (entry.modeName == "reformulate") "Reform." else "Rapide"
            val app = entry.appSource.ifBlank { entry.profileLabel }
            binding.tvHistHeader.text = "$modeTag · $app · ${entry.model} · ${entry.latencyMs} ms"
            binding.tvHistOriginal.text = "Avant : ${entry.originalText}"
            binding.tvHistCorrected.text = "Après : ${entry.correctedText}"
            binding.btnHistCopy.setOnClickListener { onCopyClick(entry.correctedText) }
        }
    }
}
