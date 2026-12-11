import 'dart:io';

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

/// 서버가 이유를 담아 거절한 응답(400 형식 틀림, 409 이미 학습 중, 503 학습 꺼짐). [message]는 서버가 쓴 그대로다.
class QTableServerException implements Exception {
  const QTableServerException(this.statusCode, this.message);

  final int statusCode;
  final String message;

  @override
  String toString() => message;
}

/// 새 표·지금 표를 학습 세션으로 재생해 잰 점수(server_train 보고서의 candidate·current).
class TrainingScore {
  const TrainingScore({required this.walkP95Median, required this.fixesPerHour});

  final double walkP95Median;
  final double fixesPerHour;

  static TrainingScore? fromJson(Object? json) {
    if (json is! Map) return null;
    final p95 = json['walkP95Median'], fph = json['fixesPerHour'];
    if (p95 is! num || fph is! num) return null;
    return TrainingScore(walkP95Median: p95.toDouble(), fixesPerHour: fph.toDouble());
  }
}

/// 서버 학습 상태(GET·POST /api/qtables/train, 2026-12-11 2단계).
class TrainingStatus {
  const TrainingStatus({
    required this.state,
    this.version,
    this.message,
    this.startedAt,
    this.finishedAt,
    this.sessionCount,
    this.skippedCount,
    this.candidate,
    this.current,
  });

  /// IDLE·RUNNING·PUBLISHED(새 표로 바꿈)·REJECTED(지금 표 유지)·FAILED
  final String state;
  final String? version;
  final String? message;
  final DateTime? startedAt;
  final DateTime? finishedAt;
  final int? sessionCount;
  final int? skippedCount;
  final TrainingScore? candidate;
  final TrainingScore? current;

  bool get running => state == 'RUNNING';

  factory TrainingStatus.fromJson(Map<String, dynamic> json) {
    DateTime? time(Object? v) => v is String ? DateTime.tryParse(v) : null;
    final report = json['report'];
    final r = report is Map ? report : const {};
    final sessions = r['sessions'], skipped = r['skipped'];
    return TrainingStatus(
      state: json['state'] as String? ?? 'IDLE',
      version: json['version'] as String?,
      message: json['message'] as String?,
      startedAt: time(json['startedAt']),
      finishedAt: time(json['finishedAt']),
      sessionCount: sessions is List ? sessions.length : null,
      skippedCount: skipped is List ? skipped.length : null,
      candidate: TrainingScore.fromJson(r['candidate']),
      current: TrainingScore.fromJson(r['current']),
    );
  }
}

/// 정답 기록 세션 올리기와 서버 학습(2026-12-11 2단계). 학습은 서버가 research의 server_train으로 하고,
/// 통과하면 GET /api/qtables/latest가 새 표를 내려준다(앱은 [서버에서 다시 받기]로 받는다).
class QTableTrainingClient {
  QTableTrainingClient(this._dio);

  final Dio _dio;

  /// 세션 zip을 올린다. 새로 저장하면 created=true, 서버에 이미 있으면 false.
  Future<({String sessionId, bool created})> uploadSession(File zip) => _call(() async {
        final form = FormData.fromMap({'file': await MultipartFile.fromFile(zip.path, filename: 'session.zip')});
        final response = await _dio.post<Map<String, dynamic>>('/api/qtables/sessions', data: form);
        final body = response.data!;
        return (sessionId: body['sessionId'] as String, created: body['created'] as bool);
      });

  Future<TrainingStatus> start() => _call(() async {
        final response = await _dio.post<Map<String, dynamic>>('/api/qtables/train');
        return TrainingStatus.fromJson(response.data!);
      });

  Future<TrainingStatus> status() => _call(() async {
        final response = await _dio.get<Map<String, dynamic>>('/api/qtables/train');
        return TrainingStatus.fromJson(response.data!);
      });

  Future<T> _call<T>(Future<T> Function() request) async {
    try {
      return await request();
    } on DioException catch (e) {
      final data = e.response?.data;
      final status = e.response?.statusCode;
      if (status != null && data is Map && data['message'] is String) {
        throw QTableServerException(status, data['message'] as String);
      }
      if (status == 413) throw const QTableServerException(413, '세션이 너무 큽니다(서버 한도 64MB).');
      rethrow;
    }
  }
}
