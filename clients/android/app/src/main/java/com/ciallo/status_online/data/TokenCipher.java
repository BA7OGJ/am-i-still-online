package com.ciallo.status_online.data;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.util.Log;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Arrays;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * 设备 Token 的本地加密。
 *
 * <p>密钥由 Android Keystore 生成并保管（不可导出）；Token 用 AES/GCM 加密后
 * 以 {@code iv + 密文} 存进 SharedPreferences。应用卸载后密钥随 Keystore 一起消失。
 * 设计稿与 docs/clients/android.md §2.2 都要求：绝不出现明文 Token、不写日志、不进剪贴板。</p>
 */
public final class TokenCipher {

    private static final String TAG = "TokenCipher";
    private static final String ALIAS = "presence_device_token_v1";
    private static final String TRANSFORMATION = "AES/GCM/NoPadding";
    private static final int TAG_BITS = 128;
    private static final String KEY_BLOB = "auth.token_blob";

    private TokenCipher() {
    }

    static void write(Context context, SharedPreferences prefs, String token) {
        write(context, prefs, KEY_BLOB, token);
    }

    /**
     * 同一把 Keystore 密钥、不同的存储槽。内嵌 tailnet 的预授权 key 用独立的槽，
     * 这样「清除服务器令牌」不会顺手把 tailnet 凭据也清掉。
     */
    static void write(Context context, SharedPreferences prefs, String slot, String token) {
        try {
            SecretKey key = key();
            Cipher cipher = Cipher.getInstance(TRANSFORMATION);
            cipher.init(Cipher.ENCRYPT_MODE, key);
            byte[] iv = cipher.getIV();
            byte[] cipherText = cipher.doFinal(token.getBytes(StandardCharsets.UTF_8));
            byte[] blob = new byte[1 + iv.length + cipherText.length];
            blob[0] = (byte) iv.length;
            System.arraycopy(iv, 0, blob, 1, iv.length);
            System.arraycopy(cipherText, 0, blob, 1 + iv.length, cipherText.length);
            prefs.edit()
                    .putString(slot, Base64.encodeToString(blob, Base64.NO_WRAP))
                    .apply();
        } catch (Exception error) {
            // Keystore 不可用时宁可存不下，也不退回明文。
            Log.w(TAG, "无法加密保存 Token：" + error.getClass().getSimpleName());
            prefs.edit().remove(slot).apply();
        }
    }

    static String read(Context context, SharedPreferences prefs) {
        return read(context, prefs, KEY_BLOB);
    }

    static String read(Context context, SharedPreferences prefs, String slot) {
        String encoded = prefs.getString(slot, null);
        if (encoded == null || encoded.isEmpty()) {
            return null;
        }
        try {
            byte[] blob = Base64.decode(encoded, Base64.NO_WRAP);
            int ivLength = blob[0] & 0xFF;
            byte[] iv = Arrays.copyOfRange(blob, 1, 1 + ivLength);
            byte[] cipherText = Arrays.copyOfRange(blob, 1 + ivLength, blob.length);
            Cipher cipher = Cipher.getInstance(TRANSFORMATION);
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(TAG_BITS, iv));
            return new String(cipher.doFinal(cipherText), StandardCharsets.UTF_8);
        } catch (Exception error) {
            Log.w(TAG, "无法解密 Token：" + error.getClass().getSimpleName());
            return null;
        }
    }

    static void clear(Context context) {
        try {
            KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
            keyStore.load(null);
            if (keyStore.containsAlias(ALIAS)) {
                keyStore.deleteEntry(ALIAS);
            }
        } catch (Exception error) {
            Log.w(TAG, "清理 Keystore 失败：" + error.getClass().getSimpleName());
        }
    }

    private static SecretKey key() throws Exception {
        KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
        keyStore.load(null);
        if (keyStore.containsAlias(ALIAS)) {
            return (SecretKey) keyStore.getKey(ALIAS, null);
        }
        KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder(
                ALIAS, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build());
        return generator.generateKey();
    }
}

