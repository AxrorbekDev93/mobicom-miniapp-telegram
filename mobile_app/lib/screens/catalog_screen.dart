import 'package:flutter/material.dart';

import '../icons.dart';
import '../api.dart';
import '../models.dart';
import '../state.dart';
import '../ui.dart';
import '../widgets/promo_row.dart';
import 'products_screen.dart';

/// Katalog tab: search field, category sections from the admin layout, then all categories.
class CatalogScreen extends StatefulWidget {
  const CatalogScreen({super.key});
  @override
  State<CatalogScreen> createState() => _CatalogScreenState();
}

class _CatalogScreenState extends State<CatalogScreen> {
  late Future<(List<CategorySection>, List<Category>)> _future;

  @override
  void initState() {
    super.initState();
    _future = _load();
  }

  Future<(List<CategorySection>, List<Category>)> _load() async {
    final api = AppScope.read(context).api;
    final results = await Future.wait([api.categoryLayout(), api.categories()]);
    return (results[0] as List<CategorySection>, results[1] as List<Category>);
  }

  void _openCategory(Category c) =>
      Navigator.of(context).push(MaterialPageRoute(builder: (_) => ProductsScreen(category: c)));

  @override
  Widget build(BuildContext context) {
    final customer = AppScope.of(context).customer;
    return Scaffold(
      appBar: AppBar(
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Katalog'),
          if (customer != null)
            Text(customer.storeName, style: const TextStyle(fontSize: 12, color: Brand.muted, fontWeight: FontWeight.w400)),
        ]),
        // Search stays pinned under the title while the content scrolls.
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(64),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 12),
            child: SearchBox(
                onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const ProductsScreen(searchMode: true)))),
          ),
        ),
      ),
      body: FutureBuilder(
        future: _future,
        builder: (context, snap) {
          if (snap.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (snap.hasError) {
            return EmptyState(
              icon: AppIcons.offline,
              text: snap.error is ApiException ? (snap.error as ApiException).message : 'Ma’lumotni yuklab bo‘lmadi',
              action: 'Qayta urinish',
              onAction: () => setState(() => _future = _load()),
            );
          }
          final (sections, all) = snap.data!;
          return RefreshIndicator(
            onRefresh: () async {
              setState(() => _future = _load());
              await _future;
            },
            child: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
              for (final (i, s) in sections.where((s) => s.categories.isNotEmpty).skip(1).indexed) ...[
                if (i > 0) const SizedBox(height: 20),
                SectionTitle(s.title),
                const SizedBox(height: 10),
                if (s.categories.length <= 2)
                  PromoRow(items: s.categories, onTap: _openCategory)
                else
                  CategoryGrid(s.categories, onTap: _openCategory),
              ],
              const SizedBox(height: 20),
              const SectionTitle('Barcha kategoriyalar'),
              const SizedBox(height: 10),
              CategoryGrid(all, onTap: _openCategory),
            ]),
          );
        },
      ),
    );
  }
}

class SearchBox extends StatelessWidget {
  const SearchBox({super.key, required this.onTap});
  final VoidCallback onTap;
  @override
  Widget build(BuildContext context) => Material(
        color: Brand.surface,
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(28), side: const BorderSide(color: Brand.line)),
        child: InkWell(
          borderRadius: BorderRadius.circular(28),
          onTap: onTap,
          child: const Padding(
            padding: EdgeInsets.symmetric(horizontal: 14, vertical: 13),
            child: Row(children: [
              Icon(AppIcons.search, color: Brand.muted, size: 18),
              SizedBox(width: 10),
              Text('Mahsulot qidirish', style: TextStyle(color: Brand.muted, fontSize: 15)),
            ]),
          ),
        ),
      );
}

class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key});
  final String text;
  @override
  Widget build(BuildContext context) =>
      Text(text, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700, color: Brand.ink));
}

/// Picture-only category tiles. The cell shape follows the section's pictures (most are square,
/// some sections use wide 5:3 banners), so the picture — which carries its own title — is never cut.
class CategoryGrid extends StatefulWidget {
  const CategoryGrid(this.items, {super.key, required this.onTap});
  final List<Category> items;
  final void Function(Category) onTap;

  @override
  State<CategoryGrid> createState() => _CategoryGridState();
}

class _CategoryGridState extends State<CategoryGrid> {
  late Future<double> _aspect;

  @override
  void initState() {
    super.initState();
    final first = widget.items.where((c) => c.imageUrl.isNotEmpty).firstOrNull;
    _aspect = first == null ? Future.value(1.0) : imageAspect(first.imageUrl);
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<double>(
        future: _aspect,
        builder: (context, snap) {
          final aspect = (snap.data ?? 1.0).clamp(.8, 2.4);
          // wide banners read better two per row
          final columns = aspect > 1.4 ? 2 : 3;
          return GridView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            itemCount: widget.items.length,
            gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: columns,
              mainAxisSpacing: 10,
              crossAxisSpacing: 10,
              childAspectRatio: aspect,
            ),
            itemBuilder: (context, i) => _CategoryTile(widget.items[i], onTap: () => widget.onTap(widget.items[i])),
          );
        },
      );
}

class _CategoryTile extends StatelessWidget {
  const _CategoryTile(this.category, {required this.onTap});
  final Category category;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final name = Center(
      child: Padding(
        padding: const EdgeInsets.all(8),
        child: Text(category.name,
            maxLines: 3,
            overflow: TextOverflow.ellipsis,
            textAlign: TextAlign.center,
            style: const TextStyle(fontSize: 12.5, color: Brand.ink, fontWeight: FontWeight.w500, height: 1.2)),
      ),
    );
    return Material(
      color: Brand.surface,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12), side: const BorderSide(color: Brand.line)),
      child: InkWell(
        onTap: onTap,
        child: Semantics(
          label: category.name,
          button: true,
          child: NetImage(category.imageUrl, fit: BoxFit.cover, fallback: name),
        ),
      ),
    );
  }
}
