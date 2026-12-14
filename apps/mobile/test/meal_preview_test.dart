import 'dart:convert';
import 'dart:typed_data';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fl_chart/fl_chart.dart';
import 'package:glucotwin/data/sync_api.dart';
import 'package:glucotwin/presentation/widgets/meal_preview.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:image_picker/image_picker.dart';

void main() {
  for (final source in ImageSource.values) {
    testWidgets('Meal preview from ${source.name} keeps estimate independent',
        (tester) async {
      final calls = <String>[];
      final api = SyncApi(client: MockClient((request) async {
        calls.add(request.url.path);
        final body = jsonDecode(request.body);
        if (request.url.path.endsWith('/estimate')) {
          expect(body['image'], 'AQID');
          return http.Response(
              '{"carbs_g":{"value":60,"low":45,"high":75}}', 200);
        }
        expect(body, {'confirmed_g': 30});
        if (calls.length == 2) {
          return http.Response('{"error":"Missing CGM"}', 422);
        }
        if (calls.length == 3) {
          return http.Response('{"error":"Model unavailable"}', 503);
        }
        return http.Response(
            jsonEncode({
              'glucose_mg_dl': List.generate(25, (i) => 110 + i),
              'assumptions': 'Constant basal. No bolus or other meals.',
            }),
            200);
      }));
      await tester.pumpWidget(MaterialApp(
          home: Scaffold(
              body: SingleChildScrollView(
                  child: MealPreview(
                      api: api,
                      pick: (picked) async {
                        expect(picked, source);
                        return XFile.fromData(Uint8List.fromList([1, 2, 3]));
                      })))));
      await tester.tap(find.text('Estimate carbs from photo'));
      await tester.pumpAndSettle();
      await tester.tap(find.text(
          source == ImageSource.camera ? 'Take photo' : 'Choose from gallery'));
      await tester.pumpAndSettle();
      expect(find.textContaining('45.0–75.0'), findsOneWidget);
      expect(calls, ['/api/meal-preview/estimate']);
      final field = find.widgetWithText(TextField, 'Carbs I expect to eat (g)');
      await tester.enterText(field, '-1');
      await tester.tap(find.text('Preview glucose'));
      await tester.pumpAndSettle();
      expect(calls.length, 1);
      await tester.enterText(field, '30');
      for (final message in [
        'Missing CGM',
        'Model unavailable',
        'Simulated glucose forecast'
      ]) {
        await tester.tap(find.text('Preview glucose'));
        await tester.pumpAndSettle();
        expect(find.text(message), findsOneWidget);
        expect(find.textContaining('Whole pictured portion · 60.0 g'),
            findsOneWidget);
      }
      expect(find.byType(LineChart), findsOneWidget);
      expect(find.text('120 min · 134.0 mg/dL'), findsOneWidget);
      expect(calls.skip(1), everyElement('/api/meal-preview/forecast'));
      await tester.enterText(field, '15');
      await tester.pumpAndSettle();
      expect(find.byType(LineChart), findsNothing);
    });
  }
}
