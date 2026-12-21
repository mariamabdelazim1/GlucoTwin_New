import 'dart:convert';
import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fl_chart/fl_chart.dart';
import 'package:glucotwin/data/sync_api.dart';
import 'package:glucotwin/presentation/widgets/meal_preview.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:image_picker/image_picker.dart';

const png =
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';

void main() {
  testWidgets(
      'photo appears before inference and a replacement clears the previous portion',
      (tester) async {
    final pending = Completer<http.Response>();
    var downloads = 0;
    var picks = 0;
    final api = SyncApi(client: MockClient((_) async {
      downloads++;
      if (downloads == 1) return pending.future;
      if (downloads == 2) return http.Response('{"error":"Try again"}', 503);
      return http.Response('{"carbs_g":{"value":40}}', 200);
    }));
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(
            body: MealPreview(
                api: api,
                pick: (_) async {
                  picks++;
                  if (picks == 2) return null;
                  return XFile.fromData(base64Decode(png));
                }))));
    await tester.tap(find.text('Estimate carbs from photo'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Take photo'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    await tester.pump();
    expect(find.byType(Image), findsOneWidget);
    expect(find.textContaining('Estimating'), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    pending.complete(http.Response('{"carbs_g":{"value":73.78}}', 200));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('½'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('½'));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byType(TextField)).controller!.text,
        '36.89');
    Future<void> change() async {
      await tester.tap(find.text('Change photo'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Choose from gallery'));
      await tester.pumpAndSettle();
    }

    await change();
    expect(downloads, 1);
    expect(tester.widget<TextField>(find.byType(TextField)).controller!.text,
        '36.89');
    await change();
    expect(find.byType(TextField), findsNothing);
    expect(find.text('Try again'), findsOneWidget);
    await tester.tap(find.text('Retry estimate'));
    await tester.pumpAndSettle();
    expect(find.text('40.0 g carbs'), findsOneWidget);
    await tester.tap(find.byTooltip('Close preview'));
    await tester.pumpAndSettle();
    expect(find.byType(Image), findsNothing);
  });

  for (final source in ImageSource.values) {
    testWidgets('Meal preview from ${source.name} keeps estimate independent',
        (tester) async {
      final calls = <String>[];
      final api = SyncApi(client: MockClient((request) async {
        calls.add(request.url.path);
        final body = jsonDecode(request.body);
        if (request.url.path.endsWith('/estimate')) {
          expect(body['image'], png);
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
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(MaterialApp(
          home: Scaffold(
              body: SingleChildScrollView(
                  child: MealPreview(
                      api: api,
                      pick: (picked) async {
                        expect(picked, source);
                        return XFile.fromData(base64Decode(png));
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
      await tester.tap(find.text('½'));
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(field).controller!.text, '30');
      expect(find.byType(Image), findsOneWidget);
      await tester.enterText(field, '30');
      for (final message in [
        'Missing CGM',
        'Model unavailable',
        'Simulated glucose forecast'
      ]) {
        await tester.ensureVisible(find.text('Preview glucose'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Preview glucose'));
        await tester.pumpAndSettle();
        expect(find.text(message), findsOneWidget);
        expect(find.text('60.0 g carbs'), findsOneWidget);
      }
      expect(find.byType(LineChart), findsOneWidget);
      expect(find.text('120 min · 134.0 mg/dL'), findsOneWidget);
      expect(calls.skip(1), everyElement('/api/meal-preview/forecast'));
      await tester.ensureVisible(field);
      await tester.pumpAndSettle();
      await tester.enterText(field, '15');
      await tester.pumpAndSettle();
      expect(find.byType(LineChart), findsNothing);
    });
  }
}
