// Opt-in network test driven by the isolated Phase 30.1 PostgreSQL E2E.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:glucotwin/data/sync_api.dart';
import 'package:http/http.dart' as http;

const email = String.fromEnvironment('PHASE301_TEST_EMAIL');
const expectedId = String.fromEnvironment('PHASE301_EXPECTED_FORECAST_ID');
const expectedEndpoints = String.fromEnvironment('PHASE301_EXPECTED_ENDPOINTS');

class _TestStore implements KeyValueStore {
  final _values = <String, String>{};

  @override
  Future<String?> read(String key) async => _values[key];

  @override
  Future<void> write(String key, String value) async {
    _values[key] = value;
  }

  @override
  Future<void> delete(String key) async {
    _values.remove(key);
  }
}

void main() {
  test('mobile client authenticates and retrieves the real R6 forecast',
      () async {
    final base = Uri.parse(SyncApi.baseUrl);
    expect(base.host, anyOf('127.0.0.1', 'localhost', '::1'));
    expect(email, endsWith('@example.test'));
    expect(expectedId, startsWith('forecast_'));

    final client = http.Client();
    addTearDown(client.close);
    final api = SyncApi(store: _TestStore(), client: client);
    final account = await api.login(email, 'test-password');
    expect(account['email'], email);
    final snapshot = await api.snapshot();
    expect(snapshot['glucoseForecastEnabled'], isTrue);

    final result = await api.request('prediction/glucose', method: 'POST');
    final forecast = result['forecast'] as Map<String, dynamic>;
    expect(forecast['id'], expectedId);
    expect(forecast['modelVersion'], 'gru-hovorka-r6-seed123-v1');
    expect(forecast['checkpointVersion'],
        '2565a0fee59e6b4ded313dbbab63630fe7c47bf401b3e08744ef7476915138a9');
    final points = forecast['points'] as List;
    expect(points.length, 24);
    final expected = jsonDecode(expectedEndpoints) as List;
    for (var i = 0; i < points.length; i++) {
      expect(points[i]['minutes'], (i + 1) * 5);
      expect((points[i]['glucoseMgDl'] as num).isFinite, isTrue);
    }
    final actual = [
      for (final minutes in [30, 60, 120])
        {
          'minutes': minutes,
          'glucoseMgDl': points[minutes ~/ 5 - 1]['glucoseMgDl']
        }
    ];
    expect(actual, expected);

    await api.signOut();
    await expectLater(
        api.request('prediction/glucose', method: 'POST'),
        throwsA(
            isA<ApiException>().having((e) => e.statusCode, 'status', 401)));
  },
      skip: email.isEmpty
          ? 'Requires the isolated Phase 30.1 E2E services'
          : false);
}
