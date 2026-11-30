import '../icons.dart';
import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../models.dart';
import '../state.dart';
import '../ui.dart';
import '../widgets/product_card.dart';

/// Product grid for one category, or a search screen when [searchMode] is set. Infinite scroll.
class ProductsScreen extends StatefulWidget {
  const ProductsScreen({super.key, this.category, this.searchMode = false});
  final Category? category;
  final bool searchMode;
  @override
  State<ProductsScreen> createState() => _ProductsScreenState();
}

class _ProductsScreenState extends State<ProductsScreen> {
  final _items = <Product>[];
  final _scroll = ScrollController();
  final _search = TextEditingController();
  Timer? _debounce;
  int _page = 0, _total = 0;
  bool _loading = false;
  String? _error;

  bool get _hasMore => _items.length < _total;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(() {
      if (_scroll.position.pixels > _scroll.position.maxScrollExtent - 400) _loadMore();
    });
    if (!widget.searchMode) _reload();
  }

  @override
  void dispose() {
    _scroll.dispose();
    _search.dispose();
    _debounce?.cancel();
    super.dispose();
  }

  Future<void> _reload() async {
    _items.clear();
    _page = 0;
    _total = 0;
    _error = null;
    await _loadMore(force: true);
  }

  Future<void> _loadMore({bool force = false}) async {
    if (_loading || (!force && !_hasMore)) return;
    setState(() => _loading = true);
    try {
      final page = await AppScope.read(context).api.products(
            categoryId: widget.category?.id,
            search: widget.searchMode ? _search.text : null,
            page: _page + 1,
          );
      setState(() {
        _page = page.page;
        _total = page.total;
        _items.addAll(page.items);
      });
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  void _onSearch(String _) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 400), () {
      if (_search.text.trim().length >= 2) {
        _reload();
      } else {
        setState(() {
          _items.clear();
          _total = 0;
        });
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final columns = MediaQuery.sizeOf(context).width > 600 ? 3 : 2;
    return Scaffold(
      appBar: AppBar(
        title: widget.searchMode
            ? TextField(
                controller: _search,
                autofocus: true,
                onChanged: _onSearch,
                textInputAction: TextInputAction.search,
                decoration: const InputDecoration(
                  hintText: 'Mahsulot nomi…',
                  border: InputBorder.none,
                  enabledBorder: InputBorder.none,
                  focusedBorder: InputBorder.none,
                  filled: false,
                ),
              )
            : Text(widget.category?.name ?? 'Mahsulotlar'),
      ),
      body: Builder(builder: (context) {
        if (_error != null && _items.isEmpty) {
          return EmptyState(icon: AppIcons.offline, text: _error!, action: 'Qayta urinish', onAction: _reload);
        }
        if (_items.isEmpty && _loading) return const Center(child: CircularProgressIndicator());
        if (_items.isEmpty) {
          return EmptyState(
            icon: widget.searchMode ? AppIcons.search : AppIcons.product,
            text: widget.searchMode
                ? (_search.text.trim().length < 2 ? 'Kamida 2 ta harf kiriting' : 'Hech narsa topilmadi')
                : 'Bu kategoriyada mavjud mahsulot yo‘q',
          );
        }
        return RefreshIndicator(
          onRefresh: _reload,
          child: CustomScrollView(controller: _scroll, slivers: [
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
              sliver: SliverToBoxAdapter(
                child: Text('$_total ta mahsulot', style: const TextStyle(color: Brand.muted, fontSize: 13)),
              ),
            ),
            SliverPadding(
              padding: const EdgeInsets.all(12),
              sliver: SliverGrid.builder(
                itemCount: _items.length,
                gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                    crossAxisCount: columns, mainAxisSpacing: 10, crossAxisSpacing: 10, childAspectRatio: .62),
                itemBuilder: (_, i) => ProductCard(_items[i]),
              ),
            ),
            if (_hasMore)
              const SliverToBoxAdapter(
                  child: Padding(padding: EdgeInsets.all(20), child: Center(child: CircularProgressIndicator()))),
          ]),
        );
      }),
    );
  }
}
