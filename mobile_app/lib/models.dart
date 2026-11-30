import 'config.dart';

double _d(dynamic v) => v == null ? 0 : (v is num ? v.toDouble() : double.tryParse('$v') ?? 0);
int _i(dynamic v) => v == null ? 0 : (v is num ? v.toInt() : int.tryParse('$v') ?? 0);
String _s(dynamic v) => v == null ? '' : '$v';

class Customer {
  Customer({required this.id, required this.phone, required this.storeName, required this.sapId, required this.status});
  final int id;
  final String phone, storeName, sapId, status;
  factory Customer.fromJson(Map<String, dynamic> j) => Customer(
      id: _i(j['id']), phone: _s(j['phone']), storeName: _s(j['store_name']), sapId: _s(j['sap_id']), status: _s(j['status']));
}

class Category {
  Category({required this.id, required this.name, required this.imageUrl, required this.gridColumns});
  final int id;
  final String name, imageUrl;
  final int gridColumns;
  factory Category.fromJson(Map<String, dynamic> j) => Category(
      id: _i(j['id']),
      name: _s(j['name']),
      imageUrl: AppConfig.mediaUrl(j['image_url'] as String?),
      gridColumns: _i(j['product_grid_columns']) == 0 ? 2 : _i(j['product_grid_columns']));
}

class CategorySection {
  CategorySection({required this.title, required this.categories});
  final String title;
  final List<Category> categories;
  factory CategorySection.fromJson(Map<String, dynamic> j) => CategorySection(
      title: _s(j['title']),
      categories: [for (final c in (j['categories'] as List? ?? [])) Category.fromJson(c['category'])]);
}

class Product {
  Product({
    required this.id,
    required this.sapId,
    required this.name,
    required this.description,
    required this.imageUrl,
    required this.currency,
    required this.basePrice,
    required this.finalPrice,
    required this.discountPercent,
    required this.localStock,
    required this.tashkentStock,
    required this.canOrderLocal,
    required this.canOrderTashkent,
    required this.defaultSource,
    required this.isNew,
    required this.categoryName,
    required this.warrantyPeriod,
    required this.warrantyNote,
    required this.cashbackPercent,
    required this.cashbackAmount,
    this.priceHidden = false,
  });
  final double cashbackPercent, cashbackAmount;

  /// Guest view: the server hides prices until the customer signs in.
  final bool priceHidden;
  final int id;
  final String sapId, name, description, imageUrl, currency, defaultSource, categoryName, warrantyPeriod, warrantyNote;
  final double basePrice, finalPrice, discountPercent;
  final int localStock, tashkentStock;
  final bool canOrderLocal, canOrderTashkent, isNew;

  bool get isDiscounted => !priceHidden && finalPrice < basePrice - 0.0001;

  /// Guest listings only contain products in stock somewhere.
  bool get available => priceHidden || canOrder;
  bool get canOrder => canOrderLocal || canOrderTashkent;
  String get bestSource => canOrderLocal ? 'local' : (canOrderTashkent ? 'tashkent' : defaultSource);
  int stockFor(String source) => source == 'tashkent' ? tashkentStock : localStock;

  factory Product.fromJson(Map<String, dynamic> j) {
    final pricing = (j['pricing'] as Map?) ?? const {};
    final warranty = (j['warranty'] as Map?) ?? const {};
    final cashback = (j['cashback'] as Map?) ?? const {};
    return Product(
      cashbackPercent: _d(cashback['percent']),
      cashbackAmount: _d(cashback['amount']),
      id: _i(j['id']),
      sapId: _s(j['sap_id']),
      name: _s(j['name']),
      description: _s(j['description']),
      imageUrl: AppConfig.mediaUrl(j['image_url'] as String?),
      currency: _s(j['currency']).isEmpty ? 'USD' : _s(j['currency']),
      basePrice: _d(pricing['base_price'] ?? j['base_price']),
      finalPrice: _d(pricing['final_price'] ?? j['final_price']),
      discountPercent: _d(pricing['discount_percent'] ?? j['discount_percent']),
      localStock: _i(j['local_stock']),
      tashkentStock: _i(j['tashkent_stock']),
      canOrderLocal: j['can_order_local'] == true,
      canOrderTashkent: j['can_order_tashkent'] == true,
      defaultSource: _s(j['default_source']).isEmpty ? 'local' : _s(j['default_source']),
      isNew: j['is_new'] == true,
      categoryName: _s(j['category_name']),
      warrantyPeriod: _s(warranty['period']),
      warrantyNote: _s(warranty['note']),
      priceHidden: j['price_hidden'] == true,
    );
  }
}

class ProductVariant {
  ProductVariant({required this.colorName, required this.product});
  final String colorName;
  final Product product;
}

class ProductDetail {
  ProductDetail({required this.product, required this.variants, required this.similar});
  final Product product;
  final List<ProductVariant> variants;
  final List<Product> similar;
  factory ProductDetail.fromJson(Map<String, dynamic> j) => ProductDetail(
        product: Product.fromJson(j['product']),
        variants: [
          for (final v in (j['variants'] as List? ?? []))
            ProductVariant(colorName: _s(v['color_name']), product: Product.fromJson(v['product']))
        ],
        similar: [for (final p in (j['similar_products'] as List? ?? [])) Product.fromJson(p)],
      );
}

class ProductPage {
  ProductPage({required this.page, required this.total, required this.items});
  final int page, total;
  final List<Product> items;
  factory ProductPage.fromJson(Map<String, dynamic> j) =>
      ProductPage(page: _i(j['page']), total: _i(j['total']), items: [for (final p in (j['items'] as List? ?? [])) Product.fromJson(p)]);
}

class CartItem {
  CartItem({
    required this.id,
    required this.sapId,
    required this.name,
    required this.imageUrl,
    required this.sourceType,
    required this.storeName,
    required this.quantity,
    required this.basePrice,
    required this.finalPrice,
    required this.lineTotal,
  });
  final int id, quantity;
  final String sapId, name, imageUrl, sourceType, storeName;
  final double basePrice, finalPrice, lineTotal;
  factory CartItem.fromJson(Map<String, dynamic> j) {
    final p = (j['pricing'] as Map?) ?? const {};
    return CartItem(
      id: _i(j['id']),
      sapId: _s(j['sap_id']),
      name: _s(j['product_name']),
      imageUrl: AppConfig.mediaUrl(j['image_url'] as String?),
      sourceType: _s(j['source_type']),
      storeName: _s(j['store_name']),
      quantity: _i(j['quantity']),
      basePrice: _d(p['base_price']),
      finalPrice: _d(p['final_price']),
      lineTotal: _d(j['line_total']),
    );
  }
}

class Cart {
  Cart({
    required this.items,
    required this.currency,
    required this.totalQty,
    required this.subtotal,
    required this.discount,
    required this.total,
    required this.firstPurchasePercent,
    required this.checkoutQuote,
    required this.useCashback,
    required this.cashbackBalance,
    required this.cashbackLimit,
    required this.cashbackSpent,
    required this.cashbackToEarn,
    required this.amountBeforeCashback,
  });
  final bool useCashback;
  final double cashbackBalance, cashbackLimit, cashbackSpent, cashbackToEarn, amountBeforeCashback;

  /// Most cashback the customer could spend on this cart (balance and admin limit).
  double get cashbackAvailable => [cashbackBalance, cashbackLimit].reduce((a, b) => a < b ? a : b);
  final List<CartItem> items;
  final String currency, checkoutQuote;
  final int totalQty, firstPurchasePercent;
  final double subtotal, discount, total;

  bool get isEmpty => items.isEmpty;

  factory Cart.fromJson(Map<String, dynamic> j) {
    final br = (j['discount_breakdown'] as Map?) ?? const {};
    final fp = (j['first_purchase_discount'] as Map?) ?? const {};
    final loyalty = (j['loyalty'] as Map?) ?? const {};
    final subtotal = _d(br['subtotal']);
    final total = _d(j['total_amount']);
    return Cart(
      items: [for (final i in (j['items'] as List? ?? [])) CartItem.fromJson(i)],
      currency: _s(j['currency']).isEmpty ? 'USD' : _s(j['currency']),
      totalQty: _i(j['total_qty']),
      subtotal: subtotal == 0 ? total : subtotal,
      discount: subtotal > total ? subtotal - total : 0,
      total: total,
      firstPurchasePercent: fp['applied'] == true ? _i(fp['percent']) : 0,
      checkoutQuote: _s(j['checkout_quote']),
      useCashback: loyalty['use_cashback'] == true,
      cashbackBalance: _d(loyalty['balance']),
      cashbackLimit: _d(loyalty['redemption_limit']),
      cashbackSpent: _d(loyalty['cashback_spent']),
      cashbackToEarn: _d(loyalty['cashback_to_earn']),
      amountBeforeCashback: _d(loyalty['amount_before_cashback']),
    );
  }
}

class CashbackEntry {
  CashbackEntry({required this.type, required this.amount, required this.balanceAfter, required this.orderNumber,
      required this.percent, required this.description, required this.createdAt});
  final String type, orderNumber, description;
  final double amount, balanceAfter;
  final double? percent;
  final DateTime? createdAt;
  bool get isIncome => amount >= 0;
  factory CashbackEntry.fromJson(Map<String, dynamic> j) => CashbackEntry(
        type: _s(j['type']),
        amount: _d(j['amount']),
        balanceAfter: _d(j['balance_after']),
        orderNumber: _s(j['order_number']),
        percent: j['cashback_percent'] == null ? null : _d(j['cashback_percent']),
        description: _s(j['description']),
        createdAt: DateTime.tryParse(_s(j['created_at']))?.toLocal(),
      );
}

class CashbackWallet {
  CashbackWallet({required this.currency, required this.balance, required this.limit, required this.earned,
      required this.spent, required this.active, required this.history});
  final String currency;
  final double balance, limit, earned, spent;
  final bool active;
  final List<CashbackEntry> history;
  factory CashbackWallet.fromJson(Map<String, dynamic> j) {
    final st = (j['statistics'] as Map?) ?? const {};
    final h = (j['history'] as Map?) ?? const {};
    return CashbackWallet(
      currency: _s(j['currency']).isEmpty ? 'USD' : _s(j['currency']),
      balance: _d(j['available_balance'] ?? j['balance']),
      limit: _d(j['redemption_limit']),
      earned: _d(st['earned']),
      spent: _d(st['spent']),
      active: _s(j['status']) == 'active',
      history: [for (final e in (h['items'] as List? ?? [])) CashbackEntry.fromJson(e)],
    );
  }
}

class OrderItem {
  OrderItem({required this.name, required this.imageUrl, required this.quantity, required this.finalPrice, required this.lineTotal});
  final String name, imageUrl;
  final int quantity;
  final double finalPrice, lineTotal;
  factory OrderItem.fromJson(Map<String, dynamic> j) => OrderItem(
      name: _s(j['product_name']),
      imageUrl: AppConfig.mediaUrl(j['image_url'] as String?),
      quantity: _i(j['quantity']),
      finalPrice: _d(j['final_price']),
      lineTotal: _d(j['line_total']));
}

class Order {
  Order({
    required this.number,
    required this.status,
    required this.currency,
    required this.totalQty,
    required this.totalAmount,
    required this.createdAt,
    required this.items,
  });
  final String number, status, currency;
  final int totalQty;
  final double totalAmount;
  final DateTime? createdAt;
  final List<OrderItem> items;
  factory Order.fromJson(Map<String, dynamic> j) => Order(
        number: _s(j['order_number']),
        status: _s(j['status']),
        currency: _s(j['currency']).isEmpty ? 'USD' : _s(j['currency']),
        totalQty: _i(j['total_qty']),
        totalAmount: _d(j['total_amount']),
        createdAt: DateTime.tryParse(_s(j['created_at']))?.toLocal(),
        items: [for (final i in (j['items'] as List? ?? [])) OrderItem.fromJson(i)],
      );
}
