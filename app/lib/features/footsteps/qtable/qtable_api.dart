import 'package:dio/dio.dart';
import 'package:footstep_core/footstep_core.dart';

/// 서버의 최신 Q 표 묶음(GET /api/qtables/latest, 2026-12-11). 서버에 묶음이 없으면(404) null.
/// 형식이 틀리면 QTableBundle.fromJson이 FormatException을 던진다.
Future<QTableBundle?> fetchQTableBundle(Dio dio) async {
  try {
    final response = await dio.get<Map<String, dynamic>>('/api/qtables/latest');
    return QTableBundle.fromJson(response.data!);
  } on DioException catch (e) {
    if (e.response?.statusCode == 404) return null;
    rethrow;
  }
}
