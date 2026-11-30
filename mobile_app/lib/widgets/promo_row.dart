import 'dart:async';

import 'package:flutter/material.dart';

import '../models.dart';
import '../ui.dart';

/// Banner categories ("Yangilik", "Outlet", ...) in one row: every banner keeps its own proportions,
/// all share the same height, the picture is shown whole (no crop) and there is no duplicated caption —
/// the banner image already carries its title. Same idea as the mini app's promo layout.
class PromoRow extends StatefulWidget {
  const PromoRow({super.key, required this.items, required this.onTap, this.gap = 10});
  final List<Category> items;
  final void Function(Category) onTap;
  final double gap;

  @override
  State<PromoRow> createState() => _PromoRowState();
}

final _aspectCache = <String, double>{};

/// Natural width/height of a network image (cached); 1.0 when it cannot be read.
Future<double> imageAspect(String url) {
  if (url.isEmpty) return Future.value(1.0);
  final cached = _aspectCache[url];
  if (cached != null) return Future.value(cached);
  final done = Completer<double>();
  final stream = NetworkImage(url).resolve(const ImageConfiguration());
  late ImageStreamListener listener;
  listener = ImageStreamListener((info, _) {
    final a = info.image.width / info.image.height;
    _aspectCache[url] = a;
    if (!done.isCompleted) done.complete(a);
    stream.removeListener(listener);
  }, onError: (_, _) {
    if (!done.isCompleted) done.complete(1.0);
    stream.removeListener(listener);
  });
  stream.addListener(listener);
  return done.future;
}

class _PromoRowState extends State<PromoRow> {
  late Future<List<double>> _aspects;

  @override
  void initState() {
    super.initState();
    _aspects = Future.wait(widget.items.map((c) => imageAspect(c.imageUrl)));
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<List<double>>(
      future: _aspects,
      builder: (context, snap) {
        final aspects = snap.data ?? List.filled(widget.items.length, 1.6);
        return LayoutBuilder(builder: (context, box) {
          final sum = aspects.fold<double>(0, (a, b) => a + b);
          final height = (box.maxWidth - widget.gap * (widget.items.length - 1)) / sum;
          return SizedBox(
            height: height,
            child: Row(children: [
              for (var i = 0; i < widget.items.length; i++) ...[
                if (i > 0) SizedBox(width: widget.gap),
                SizedBox(
                  width: height * aspects[i],
                  child: _Banner(widget.items[i], onTap: () => widget.onTap(widget.items[i])),
                ),
              ],
            ]),
          );
        });
      },
    );
  }
}

class _Banner extends StatelessWidget {
  const _Banner(this.category, {required this.onTap});
  final Category category;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Material(
        color: Brand.surface,
        clipBehavior: Clip.antiAlias,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(Brand.radius * 2)),
        child: InkWell(
          onTap: onTap,
          child: category.imageUrl.isEmpty
              ? Center(child: Text(category.name, style: const TextStyle(fontWeight: FontWeight.w600, color: Brand.ink)))
              : Semantics(label: category.name, child: NetImage(category.imageUrl, fit: BoxFit.cover)),
        ),
      );
}
