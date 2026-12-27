package com.jarvis.phone

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/** Settings on the phone. The API key is encrypted with a key that never leaves Android's keystore. */
class Vault(context: Context) {
    private val prefs = context.getSharedPreferences("jarvis", Context.MODE_PRIVATE)

    var agreed: Boolean
        get() = prefs.getBoolean("agreed", false)
        set(value) = prefs.edit().putBoolean("agreed", value).apply()

    var language: String
        get() = prefs.getString("language", "en-IN")!!
        set(value) = prefs.edit().putString("language", value).apply()

    val hasKey get() = prefs.contains("key")

    var apiKey: String?
        get() = try {
            prefs.getString("key", null)?.let {
                val raw = Base64.decode(it, Base64.NO_WRAP)
                val cipher = Cipher.getInstance(AES)
                cipher.init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, raw, 0, 12))
                String(cipher.doFinal(raw, 12, raw.size - 12), Charsets.UTF_8)
            }
        } catch (e: java.security.GeneralSecurityException) {
            null            // the keystore was emptied: ask for the key again
        }
        set(value) {
            if (value == null) return prefs.edit().remove("key").apply()
            val cipher = Cipher.getInstance(AES)
            cipher.init(Cipher.ENCRYPT_MODE, secret())
            prefs.edit().putString("key",
                Base64.encodeToString(cipher.iv + cipher.doFinal(value.toByteArray()), Base64.NO_WRAP)).apply()
        }

    val books = object : Store {
        override fun get(key: String) = prefs.getString("$ $key", null)?.toDoubleOrNull()
        override fun put(key: String, value: Double) {
            if (!prefs.edit().putString("$ $key", value.toString()).commit())
                throw java.io.IOException("The spending could not be written down.")
        }
    }

    private fun secret(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(NAME, null) as? SecretKey)?.let { return it }
        val maker = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        maker.init(KeyGenParameterSpec.Builder(NAME, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build())
        return maker.generateKey()
    }

    private companion object {
        const val AES = "AES/GCM/NoPadding"
        const val NAME = "jarvis-api-key"
    }
}
