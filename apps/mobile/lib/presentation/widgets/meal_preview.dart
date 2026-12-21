import 'dart:convert';
import 'dart:math' as math;
import 'dart:typed_data';
import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../../core/constants/app_colors.dart';
import '../../data/sync_api.dart';

const _navy = AppColors.portalNavy;
const _teal = Color(0xff007969);
const _gap = SizedBox(height: 12);

Future<ImageSource?> _source(BuildContext context) =>
    showModalBottomSheet<ImageSource>(
      context: context,
      showDragHandle: true,
      builder: (sheet) => SafeArea(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
        for (final source in ImageSource.values)
          ListTile(
            leading: Icon(
                source == ImageSource.camera
                    ? Icons.camera_alt_rounded
                    : Icons.photo_library_rounded,
                color: _teal),
            title: Text(source == ImageSource.camera
                ? 'Take photo'
                : 'Choose from gallery'),
            onTap: () => Navigator.pop(sheet, source),
          ),
        _gap,
      ])),
    );

class MealPreview extends StatelessWidget {
  const MealPreview({super.key, required this.api, this.pick});
  final SyncApi api;
  final Future<XFile?> Function(ImageSource)? pick;

  Future<XFile?> _pick(ImageSource source) =>
      pick?.call(source) ??
      ImagePicker().pickImage(
          source: source,
          maxWidth: 1600,
          maxHeight: 1600,
          imageQuality: 88,
          requestFullMetadata: false);

  @override
  Widget build(BuildContext context) => SizedBox(
      width: 340,
      child: Column(children: [
        SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              style: FilledButton.styleFrom(
                  backgroundColor: _teal, minimumSize: const Size(0, 48)),
              icon: const Icon(Icons.add_a_photo_outlined),
              label: const Text('Estimate carbs from photo'),
              onPressed: () async {
                FocusScope.of(context).unfocus();
                final source = await _source(context);
                if (source == null || !context.mounted) return;
                await Navigator.of(context).push(MaterialPageRoute<void>(
                    fullscreenDialog: true,
                    builder: (_) =>
                        _MealPhoto(api: api, source: source, pick: _pick)));
              },
            )),
        const SizedBox(height: 6),
        const Text(
            'Photos are sent for estimation. Only Save logs the manual fields above.',
            style: TextStyle(fontSize: 12, color: _navy)),
      ]));
}

class _MealPhoto extends StatefulWidget {
  const _MealPhoto(
      {required this.api, required this.source, required this.pick});
  final SyncApi api;
  final ImageSource source;
  final Future<XFile?> Function(ImageSource) pick;
  @override
  State<_MealPhoto> createState() => _MealPhotoState();
}

class _MealPhotoState extends State<_MealPhoto> {
  final grams = TextEditingController();
  final scroll = ScrollController();
  Uint8List? image;
  JsonMap? estimate, result;
  String? error;
  String? progress = 'Opening photo…';
  double? fraction;

  @override
  void initState() {
    super.initState();
    choose(widget.source);
  }

  @override
  void dispose() {
    clearPhotoCache();
    scroll.dispose();
    grams.dispose();
    super.dispose();
  }

  void clearPhotoCache() {
    final bytes = image;
    if (bytes != null) MemoryImage(bytes).evict();
  }

  Future<void> choose(ImageSource source) async {
    setState(() {
      progress = 'Opening photo…';
      error = null;
    });
    try {
      final file = await widget.pick(source);
      if (!mounted) return;
      if (file == null) {
        if (image == null) {
          Navigator.pop(context);
        }
        return;
      }
      if (await file.length() > 3750000) {
        throw ApiException('Choose a smaller photo (under 3.75 MB).');
      }
      final bytes = await file.readAsBytes();
      if (!mounted) return;
      if (bytes.isEmpty) {
        throw ApiException('This photo is empty. Choose another.');
      }
      setState(() {
        clearPhotoCache();
        image = bytes;
        estimate = null;
        result = null;
        fraction = null;
        grams.clear();
      });
      await analyze();
    } on ApiException catch (e) {
      if (mounted) setState(() => error = e.message);
    } catch (_) {
      if (mounted) {
        setState(() => error =
            'Could not open that photo. Check access or choose another.');
      }
    } finally {
      if (mounted) setState(() => progress = null);
    }
  }

  Future<void> analyze() async {
    setState(() {
      progress = 'Estimating the whole portion…';
      error = null;
    });
    try {
      final response = await widget.api.request('meal-preview/estimate',
          method: 'POST', data: {'image': base64Encode(image!)});
      if (!mounted) return;
      final carbs = response['carbs_g'] as JsonMap;
      final value = carbs['value'] as num;
      if (!value.isFinite || value < 0) throw const FormatException();
      estimate = carbs;
      select(1);
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error =
          'Could not estimate this photo. Try a clearer view of your plate.';
    } finally {
      if (mounted) setState(() => progress = null);
    }
  }

  void select(double part) {
    final amount = (estimate!['value'] as num) * part;
    grams.text = amount.toStringAsFixed(2).replaceFirst(RegExp(r'\.?0+$'), '');
    setState(() {
      fraction = part;
      result = null;
      error = null;
    });
  }

  Future<void> preview() async {
    FocusScope.of(context).unfocus();
    final amount = double.tryParse(grams.text.trim().replaceAll(',', '.'));
    if (amount == null || !amount.isFinite || amount < 0) {
      setState(() => error = 'Enter non-negative carbohydrate grams.');
      return;
    }
    setState(() {
      progress = 'Simulating the next two hours…';
      error = null;
      result = null;
    });
    try {
      result = await widget.api.previewMeal(amount);
    } on ApiException catch (e) {
      error = e.message;
    } catch (_) {
      error = 'Preview unavailable. Your photo estimate is still here.';
    } finally {
      if (mounted) {
        setState(() => progress = null);
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted && scroll.hasClients) {
            scroll.animateTo(scroll.position.maxScrollExtent,
                duration: const Duration(milliseconds: 320),
                curve: Curves.easeOut);
          }
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final carbs = estimate;
    final busy = progress != null;
    final photo = image;
    final content = _content(context, busy, photo, carbs);
    return Scaffold(
        backgroundColor: AppColors.portalBackground,
        appBar: AppBar(
          title: const Text('Meal preview'),
          leading: IconButton(
              tooltip: 'Close preview',
              icon: const Icon(Icons.close),
              onPressed: () => Navigator.pop(context)),
          actions: [
            TextButton.icon(
                onPressed: busy
                    ? null
                    : () async {
                        final source = await _source(context);
                        if (source != null && mounted) await choose(source);
                      },
                icon: const Icon(Icons.cameraswitch_outlined),
                label: Text(photo == null ? 'Choose photo' : 'Change photo'))
          ],
        ),
        body: SafeArea(
            top: false,
            child: SingleChildScrollView(
                controller: scroll,
                keyboardDismissBehavior:
                    ScrollViewKeyboardDismissBehavior.onDrag,
                padding: const EdgeInsets.fromLTRB(16, 14, 16, 24),
                child: Center(
                    child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 520),
                        child: content)))));
  }

  Widget _content(
      BuildContext context, bool busy, Uint8List? photo, JsonMap? carbs) {
    String fmt(num value) => value.toStringAsFixed(1);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _Panel(
          child:
              Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (photo != null) _PhotoTile(bytes: photo),
        if (carbs != null) ...[
          _gap,
          const Text('Whole pictured portion',
              style: TextStyle(fontWeight: FontWeight.w600, color: _navy)),
          Text('${fmt(carbs['value'])} g carbs',
              style: const TextStyle(
                  fontSize: 29, fontWeight: FontWeight.w800, color: _teal)),
          if (carbs['low'] is num && carbs['high'] is num)
            Text(
                'Estimated 80% range · ${fmt(carbs['low'])}–${fmt(carbs['high'])} g',
                style: const TextStyle(color: _navy)),
        ],
        if (busy && carbs == null) _Progress(progress!),
      ])),
      if (carbs != null) ...[
        _gap,
        _Panel(
            child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
              const Text('How much will you eat?',
                  style: TextStyle(
                      fontWeight: FontWeight.w700, fontSize: 18, color: _navy)),
              _gap,
              Row(children: [
                for (final entry
                    in {0.25: '¼', 0.5: '½', 0.75: '¾', 1.0: 'All'}.entries)
                  Expanded(
                      child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 3),
                          child: _Portion(
                              label: entry.value,
                              part: entry.key,
                              selected: fraction == entry.key,
                              tap: busy ? null : () => select(entry.key)))),
              ]),
              const SizedBox(height: 18),
              TextField(
                  controller: grams,
                  enabled: !busy,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  onChanged: (_) => setState(() {
                        fraction = null;
                        result = null;
                        error = null;
                      }),
                  decoration: const InputDecoration(
                      labelText: 'Carbs I expect to eat (g)',
                      border: OutlineInputBorder())),
              _gap,
              FilledButton.icon(
                  onPressed: busy ? null : preview,
                  style: FilledButton.styleFrom(
                      backgroundColor: _navy, minimumSize: const Size(0, 48)),
                  icon: const Icon(Icons.show_chart),
                  label: const Text('Preview glucose')),
              if (busy) _Progress(progress!),
            ])),
      ],
      if (error != null) ...[
        _gap,
        Semantics(
            liveRegion: true,
            child: Text(error!,
                style: TextStyle(color: Theme.of(context).colorScheme.error))),
        if (photo != null && carbs == null)
          TextButton.icon(
              onPressed: busy ? null : analyze,
              icon: const Icon(Icons.refresh),
              label: const Text('Retry estimate')),
      ],
      if (result != null) ...[_gap, _Panel(child: _Forecast(result!))],
      _gap,
      const Text('Preview only · No meal is logged',
          textAlign: TextAlign.center,
          style: TextStyle(fontSize: 12, color: _navy)),
    ]);
  }
}

class _PhotoTile extends StatelessWidget {
  const _PhotoTile({required this.bytes});
  final Uint8List bytes;

  void expand(BuildContext context) {
    showDialog<void>(
      context: context,
      builder: (dialog) => Dialog.fullscreen(
        backgroundColor: _navy,
        child: SafeArea(
            child: Stack(fit: StackFit.expand, children: [
          InteractiveViewer(
              maxScale: 5,
              child: Image.memory(bytes,
                  fit: BoxFit.contain, semanticLabel: 'Full meal photo')),
          Align(
              alignment: Alignment.topRight,
              child: IconButton.filled(
                  tooltip: 'Close photo',
                  icon: const Icon(Icons.close),
                  onPressed: () => Navigator.pop(dialog))),
        ])),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => ClipRRect(
        borderRadius: BorderRadius.circular(18),
        child: Image.memory(
          bytes,
          semanticLabel: 'Your meal photo',
          height: 215,
          fit: BoxFit.cover,
          errorBuilder: (_, __, ___) => const SizedBox(
              height: 110, child: Center(child: Text('Photo unavailable'))),
          frameBuilder: (context, child, frame, _) => frame == null
              ? child
              : Semantics(
                  button: true,
                  label: 'View full photo',
                  child: GestureDetector(
                    onTap: () => expand(context),
                    child: Stack(alignment: Alignment.bottomRight, children: [
                      SizedBox(width: double.infinity, child: child),
                      Container(
                          margin: const EdgeInsets.all(10),
                          padding: const EdgeInsets.all(9),
                          decoration: const BoxDecoration(
                              color: Color(0xbb072e50), shape: BoxShape.circle),
                          child: const Icon(Icons.open_in_full_rounded,
                              color: Colors.white, size: 20)),
                    ]),
                  )),
        ),
      );
}

class _Panel extends StatelessWidget {
  const _Panel({required this.child});
  final Widget child;
  @override
  Widget build(BuildContext context) => Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: AppColors.portalBorder)),
      child: child);
}

class _Progress extends StatelessWidget {
  const _Progress(this.message);
  final String message;
  @override
  Widget build(BuildContext context) => Semantics(
      liveRegion: true,
      child: Column(children: [
        _gap,
        const LinearProgressIndicator(color: _teal),
        _gap,
        Text(message),
      ]));
}

class _Portion extends StatelessWidget {
  const _Portion(
      {required this.label,
      required this.part,
      required this.selected,
      required this.tap});
  final String label;
  final double part;
  final bool selected;
  final VoidCallback? tap;
  @override
  Widget build(BuildContext context) {
    final ink = selected ? Colors.white : _teal;
    return Semantics(
        button: true,
        selected: selected,
        label: '${(part * 100).round()} percent of meal',
        child: InkWell(
            onTap: tap,
            borderRadius: BorderRadius.circular(16),
            child: AnimatedContainer(
                duration: const Duration(milliseconds: 180),
                padding: const EdgeInsets.symmetric(vertical: 9),
                decoration: BoxDecoration(
                    color: selected ? _teal : const Color(0xffe4f6f2),
                    borderRadius: BorderRadius.circular(16)),
                child: Column(children: [
                  SizedBox.square(
                      dimension: 21,
                      child: ExcludeSemantics(
                          child: CircularProgressIndicator(
                              value: part,
                              strokeWidth: 5,
                              color: ink,
                              backgroundColor: ink.withAlpha(48)))),
                  const SizedBox(height: 6),
                  Text(label,
                      style: TextStyle(
                          color: ink,
                          fontSize: 17,
                          fontWeight: FontWeight.bold))
                ]))));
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
      const Text('Simulated glucose forecast',
          style: TextStyle(
              color: _navy, fontSize: 18, fontWeight: FontWeight.w700)),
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
                  color: _teal,
                  belowBarData: BarAreaData(
                      show: true,
                      gradient: const LinearGradient(
                          begin: Alignment.topCenter,
                          end: Alignment.bottomCenter,
                          colors: [Color(0x4424bfad), Color(0x0224bfad)])),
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
      _gap,
      const Text('Research simulation only. Do not use for dosing.',
          style: TextStyle(fontWeight: FontWeight.w600)),
    ]);
  }
}
