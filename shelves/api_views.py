import logging

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.response import Response

from product_catalog.models import Product

from .forms import ShelfForm, ShelfItemForm
from .models import SavedShelf, Shelf, ShelfItem
from .serializers import ShelfSerializer
from .views import comparison_data, detail_json, paginate, product_card, public_shelves, shelves_with_counts, visible_shelf

logger = logging.getLogger(__name__)


def page_data(page):
    return {"results": ShelfSerializer(page, many=True).data, "page": page.number,
            "num_pages": page.paginator.num_pages, "count": page.paginator.count}


def form_errors(form):
    return Response({"errors": {field: [e["message"] for e in errors]
                                for field, errors in form.errors.get_json_data().items()}},
                    status=status.HTTP_400_BAD_REQUEST)


def form_data(request, shelf=None):
    if not isinstance(request.data, dict):
        return None
    # Omitted fields keep their stored value, so a PUT without is_private never makes a private shelf public.
    current = {field: getattr(shelf, field) for field in ShelfForm._meta.fields} if shelf else {}
    return {**current, **request.data.dict()} if hasattr(request.data, "dict") else {**current, **request.data}


def bad_body():
    return Response({"errors": {"body": ["Data harus berupa objek JSON."]}}, status=status.HTTP_400_BAD_REQUEST)


def counted(pk):
    return ShelfSerializer(shelves_with_counts().get(pk=pk)).data


@api_view(["GET", "POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticatedOrReadOnly])
def shelf_list(request):
    if request.method == "POST":
        data = form_data(request)
        if data is None:
            return bad_body()
        form = ShelfForm(data)
        if not form.is_valid():
            return form_errors(form)
        shelf = form.save(commit=False)
        shelf.owner = request.user
        shelf.save()
        return Response(counted(shelf.pk), status=status.HTTP_201_CREATED)
    return Response(page_data(paginate(request, public_shelves(request)[1])))


@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def shelf_mine(request):
    shelves = shelves_with_counts()
    return Response({
        "own": page_data(paginate(request, shelves.filter(owner=request.user))),
        "saved": page_data(paginate(request, shelves.filter(saves__user=request.user, is_private=False)
                                    .exclude(owner=request.user), "saved_page")),
    })


@api_view(["GET", "PUT", "DELETE"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticatedOrReadOnly])
def shelf_detail(request, pk):
    if request.method == "GET":
        shelf = visible_shelf(request, pk)
        data = detail_json(shelf, *comparison_data(request, shelf, request.GET.getlist("compare")))
        return Response({**data, "notes": shelf.notes, "is_owner": shelf.owner_id == request.user.pk})
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    if request.method == "DELETE":
        shelf.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    data = form_data(request, shelf)
    if data is None:
        return bad_body()
    form = ShelfForm(data, instance=shelf)
    if not form.is_valid():
        return form_errors(form)
    form.save()
    return Response(counted(shelf.pk))


@api_view(["GET"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def shelf_candidates(request, pk):
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    query = request.GET.get("q", "").strip()[:100]
    products = Product.objects.filter(is_active=True).order_by("product_name", "pk")
    if query:
        products = products.filter(Q(product_name__icontains=query) | Q(brand__icontains=query))
    in_shelf = set(shelf.items.values_list("product_id", flat=True))
    page = paginate(request, products)
    return Response({"results": [{**product_card(p), "in_shelf": p.pk in in_shelf} for p in page],
                     "page": page.number, "num_pages": page.paginator.num_pages, "count": page.paginator.count})


@api_view(["POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
@transaction.atomic
def shelf_item_add(request, pk):
    shelf = get_object_or_404(Shelf.objects.select_for_update(), pk=pk, owner=request.user)
    data = form_data(request)
    if data is None:
        return bad_body()
    form = ShelfItemForm(data, shelf=shelf)
    if not form.is_valid():
        return form_errors(form)
    try:
        with transaction.atomic():
            item = form.save()
    except IntegrityError:
        logger.warning("Duplicate product %s on shelf %s", form.cleaned_data["product"].pk, shelf.pk)
        return Response({"errors": {"product": ["Produk ini sudah ada di shelf."]}},
                        status=status.HTTP_400_BAD_REQUEST)
    shelf.save(update_fields=["updated_at"])
    return Response({"product": product_card(item.product), "item_count": shelf.items.count()},
                    status=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def shelf_item_remove(request, pk, product_id):
    shelf = get_object_or_404(Shelf, pk=pk, owner=request.user)
    get_object_or_404(ShelfItem, shelf=shelf, product_id=product_id).delete()
    shelf.save(update_fields=["updated_at"])
    return Response({"item_count": shelf.items.count()})


@api_view(["PUT"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
@transaction.atomic
def shelf_item_order(request, pk):
    shelf = get_object_or_404(Shelf.objects.select_for_update(), pk=pk, owner=request.user)
    ids = request.data.get("products") if isinstance(request.data, dict) else None
    items = {item.product_id: item for item in shelf.items.all()}
    if not isinstance(ids, list) or sorted(map(str, ids)) != sorted(map(str, items)):
        return Response({"errors": {"products": ["Kirim semua id produk di shelf ini, masing-masing sekali."]}},
                        status=status.HTTP_400_BAD_REQUEST)
    for position, product_id in enumerate(ids):
        items[int(product_id)].position = position
    ShelfItem.objects.bulk_update(items.values(), ["position"])
    shelf.save(update_fields=["updated_at"])
    return Response({"products": [int(i) for i in ids]})


@api_view(["POST"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
@transaction.atomic
def shelf_duplicate(request, pk):
    source = visible_shelf(request, pk)
    copy = Shelf.objects.create(
        owner=request.user, name=f"{source.name} (salinan)"[:Shelf._meta.get_field("name").max_length],
        store_context=source.store_context, description=source.description, notes=source.notes, is_private=True)
    ShelfItem.objects.bulk_create(ShelfItem(shelf=copy, product=item.product, position=item.position)
                                  for item in source.items.all())
    return Response(counted(copy.pk), status=status.HTTP_201_CREATED)


@api_view(["PUT", "DELETE"])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def shelf_save(request, pk):
    shelf = visible_shelf(request, pk)
    if request.method == "PUT":
        SavedShelf.objects.get_or_create(user=request.user, shelf=shelf)
    else:
        SavedShelf.objects.filter(user=request.user, shelf=shelf).delete()
    return Response({"saved": request.method == "PUT", "save_count": shelf.saves.count()})
