import 'dart:convert';
import 'dart:typed_data';

import 'package:shared_preferences/shared_preferences.dart';

class ProfilePhotoStorage {
  static String _key(String username) => 'profile_photo_$username';

  static Future<void> save(String username, Uint8List bytes) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_key(username), base64Encode(bytes));
  }

  static Future<Uint8List?> load(String username) async {
    final prefs = await SharedPreferences.getInstance();
    final encoded = prefs.getString(_key(username));
    if (encoded == null || encoded.isEmpty) return null;
    try {
      return base64Decode(encoded);
    } catch (_) {
      return null;
    }
  }

  static Future<void> clear(String username) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_key(username));
  }
}
