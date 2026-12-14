import 'dart:convert';
import 'dart:math' as math;
import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../../data/sync_api.dart';

class MealPreview extends StatefulWidget {
  const MealPreview({super.key, required this.api, this.pick});
  final SyncApi api;
  final Future<XFile?> Function(ImageSource)? pick;

  @override
  State<MealPreview> createState() => _MealPreviewState();
}

class _MealPreviewState extends State<MealPreview> {
  final grams = TextEditingController();
  JsonMap? estimate, result;
  String? error;
  bool busy = false;

  @override
  void dispose() {
    grams.dispose();
    super.dispose();
  }

  Future<void> run(Future<void> Function() action) async {
    setState(() {
      busy = true;
      error = null;
      result = null;
    });
    try {
      await action();
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Could not complete preview. Check photo access or try again.';
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> photo() async {
    final source = await showModalBottomSheet<ImageSource>(
      context: context,
      builder: (sheet) => SafeArea(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
        for (final source in ImageSource.values)
          ListTile(
            leading: Icon(source == ImageSource.camera
                ? Icons.camera_alt
                : Icons.photo_library),
            title: Text(source == ImageSource.camera
                ? 'Take photo'
                : 'Choose from gallery'),
            onTap: () => Navigator.pop(sheet, source),
          ),
      ])),
    );
    if (source == null || !mounted) return;
    await run(() async {
      final file = await (widget.pick?.call(source) ??
          ImagePicker().pickImage(
              source: source,
              maxWidth: 1600,
              maxHeight: 1600,
              imageQuality: 88,
              requestFullMetadata: false));
      if (file == null || !mounted) return;
      setState(() => estimate = null);
      if (await file.length() > 3750000) {
        throw ApiException('Choose a smaller photo (under 3.75 MB).');
      }
      final bytes = await file.readAsBytes();
      if (!mounted) return;
      final response = await widget.api.request('meal-preview/estimate',
          method: 'POST', data: {'image': base64Encode(bytes)});
      if (!mounted) return;
      estimate = response['carbs_g'] as JsonMap;
      grams.text = (estimate!['value'] as num).toString();
    });
  }

  Future<void> preview() => run(() async {
        FocusScope.of(context).unfocus();
        final amount = double.tryParse(grams.text.trim());
        if (amount == null || !amount.isFinite || amount < 0) {
          throw ApiException('Enter non-negative carbohydrate grams.');
        }
        result = await widget.api.previewMeal(amount);
      });

  @override
  Widget build(BuildContext context) {
    final carbs = estimate;
    String fmt(num value) => value.toStringAsFixed(1);
    return SizedBox(
        width: 340,
        child:
            Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          OutlinedButton.icon(
              onPressed: busy ? null : photo,
              icon: const Icon(Icons.add_a_photo_outlined),
              label: const Text('Estimate carbs from photo')),
          const Text(
              'Photos are sent for estimation. Save logs only the manual fields above.',
              style: TextStyle(fontSize: 12)),
          if (carbs != null) ...[
            const SizedBox(height: 12),
            Text('Whole pictured portion · ${fmt(carbs['value'])} g',
                style: Theme.of(context).textTheme.titleMedium),
            if (carbs['low'] is num && carbs['high'] is num)
              Text(
                  'Estimated 80% range · ${fmt(carbs['low'])}–${fmt(carbs['high'])} g'),
            const SizedBox(height: 16),
            TextField(
                controller: grams,
                enabled: !busy,
                keyboardType:
                    const TextInputType.numberWithOptions(decimal: true),
                onChanged: (_) => setState(() {
                      result = null;
                      error = null;
                    }),
                decoration: const InputDecoration(
                    labelText: 'Carbs I expect to eat (g)',
                    border: OutlineInputBorder())),
            const SizedBox(height: 8),
            FilledButton(
                onPressed: busy ? null : preview,
                child: const Text('Preview glucose')),
          ],
          if (busy) const LinearProgressIndicator(),
          if (error != null)
            Text(error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error)),
          if (result != null) _Forecast(result!),
        ]));
  }
}

class _Forecast extends StatelessWidget {
  const _Forecast(this.data);
  final JsonMap data;
  @override
  Widget build(BuildContext context) {
    final values = (data['glucose_mg_dl'] as List).cast<num>();
    final low = values.reduce(math.min);
    final high = values.reduce(math.max);
    final step = math.max(5, ((high - low) / 20).ceil() * 5).toDouble();
    final bottom = (low / step).floor() * step;
    final top = math.max(bottom + 2 * step, (high / step).ceil() * step);
    const hidden = AxisTitles(sideTitles: SideTitles(showTitles: false));
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const SizedBox(height: 12),
      Text('Simulated glucose forecast',
          style: Theme.of(context).textTheme.titleMedium),
      const Text('mg/dL', style: TextStyle(fontSize: 12)),
      const SizedBox(height: 10),
      SizedBox(
          height: 150,
          child: LineChart(LineChartData(
            minY: bottom,
            maxY: top,
            gridData:
                FlGridData(horizontalInterval: step, verticalInterval: 30),
            minX: 0,
            maxX: 120,
            borderData: FlBorderData(show: false),
            titlesData: FlTitlesData(
                topTitles: hidden,
                rightTitles: hidden,
                leftTitles: AxisTitles(
                    sideTitles: SideTitles(
                        showTitles: true,
                        reservedSize: 42,
                        interval: step,
                        getTitlesWidget: (value, _) => Text(
                            value.toInt().toString(),
                            style: const TextStyle(fontSize: 12)))),
                bottomTitles: AxisTitles(
                    sideTitles: SideTitles(
                        showTitles: true,
                        interval: 30,
                        getTitlesWidget: (value, _) => Text(
                            value.toInt().toString(),
                            style: const TextStyle(fontSize: 12))))),
            lineBarsData: [
              LineChartBarData(
                  spots: [
                    for (var i = 0; i < values.length; i++)
                      FlSpot(i * 5.0, values[i].toDouble())
                  ],
                  color: Theme.of(context).colorScheme.primary,
                  barWidth: 3,
                  dotData: const FlDotData(show: false))
            ],
          ))),
      const Center(child: Text('Minutes after meal')),
      const SizedBox(height: 8),
      Wrap(spacing: 16, runSpacing: 6, children: [
        for (final i in [0, 6, 12, 24])
          Text(
              '${i == 0 ? "Start" : "${i * 5} min"} · ${values[i].toStringAsFixed(1)} mg/dL'),
      ]),
      const SizedBox(height: 8),
      Text(data['assumptions'] as String),
      const Text('Research simulation only. Do not use for dosing.',
          style: TextStyle(fontWeight: FontWeight.w600)),
    ]);
  }
}
