from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticatedOrReadOnly
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from product_catalog.models import Product

from .forms import RecommendationForm, RecommendationReasonForm, replacement_candidates
from .models import Recommendation, RecommendationVote
from .serializers import RecommendationProductSerializer, RecommendationSerializer
from .views import PAGE_SIZE, filter_recommendations, recommendations_with_vote_counts


@method_decorator(never_cache, name="dispatch")
class RecommendationAPIView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticatedOrReadOnly]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]


def visible_items(user):
    items = recommendations_with_vote_counts()
    if user.is_authenticated:
        vote = RecommendationVote.objects.filter(recommendation_id=OuterRef("pk"), user=user)
        items = items.annotate(viewer_vote=Subquery(vote.values("value")[:1]))
    return items


def paginated(rows, params, serializer, **options):
    page = Paginator(rows, PAGE_SIZE).get_page(params.get("page"))
    return Response({"results": serializer(page.object_list, many=True, **options).data,
                     "page": page.number, "num_pages": page.paginator.num_pages})


def item_response(user, pk, status=200):
    item = get_object_or_404(visible_items(user), pk=pk)
    return Response(RecommendationSerializer(item, context={"user": user}).data, status=status)


def payload(request, **fields):
    data = request.data
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Kirim objek JSON."})
    errors = {key: "Kolom tidak dikenali." for key in data.keys() - fields.keys()}
    for key, expected in fields.items():
        # JSON booleans are not integers even though bool subclasses int in Python.
        if type(data.get(key)) is not expected:
            errors[key] = "Nilai tidak ada atau tipe tidak sesuai."
    if errors:
        raise ValidationError(errors)
    return data


def locked_item(pk):
    # Lock the parent, not a grouped/annotated vote queryset (invalid on PostgreSQL).
    return get_object_or_404(Recommendation.objects.select_for_update(of=("self",)), pk=pk,
                             source_product__is_active=True, replacement_product__is_active=True)


def owned_item(pk, user):
    item = locked_item(pk)
    if item.author_id != user.pk:
        raise PermissionDenied("Hanya pembuat rekomendasi yang dapat mengubahnya.")
    return item


class RecommendationList(RecommendationAPIView):
    def get(self, request):
        params = request.query_params
        items = filter_recommendations(visible_items(request.user), params.get("q", "").strip(), params.get("urutan"))
        return paginated(items, params, RecommendationSerializer, context={"user": request.user})

    def post(self, request):
        data = payload(request, source_product=int, replacement_product=int, reason=str)
        source = get_object_or_404(eligible_sources(), pk=data["source_product"])
        if not Product.objects.filter(pk=data["replacement_product"]).exists():
            raise NotFound("Produk pengganti tidak ditemukan.")
        form = RecommendationForm(data, source_product=source)
        if not form.is_valid():
            raise ValidationError(form.errors)
        try:
            with transaction.atomic():
                item = form.save(author=request.user)
        except IntegrityError:
            # The unique constraint also covers another writer winning after validation.
            if Recommendation.objects.filter(source_product=source, replacement_product_id=data["replacement_product"]).exists():
                raise ValidationError({"replacement_product": "Rekomendasi penggantian ini sudah ada."})
            raise
        return item_response(request.user, item.pk, status=201)


class RecommendationDetail(RecommendationAPIView):
    def get(self, request, pk):
        return item_response(request.user, pk)

    @transaction.atomic
    def patch(self, request, pk):
        item = owned_item(pk, request.user)
        form = RecommendationReasonForm(payload(request, reason=str), instance=item)
        if not form.is_valid():
            raise ValidationError(form.errors)
        form.save()
        return item_response(request.user, pk)

    @transaction.atomic
    def delete(self, request, pk):
        owned_item(pk, request.user).delete()
        return Response(status=204)


class RecommendationVoteDetail(RecommendationAPIView):
    @staticmethod
    def target(pk, user):
        item = locked_item(pk)
        if item.author_id == user.pk:
            raise PermissionDenied("Kamu tidak dapat memberi suara pada rekomendasimu sendiri.")
        return item

    @transaction.atomic
    def put(self, request, pk):
        item = self.target(pk, request.user)
        value = payload(request, value=int)["value"]
        if value not in dict(RecommendationVote.VOTE_CHOICES):
            raise ValidationError({"value": "Pilihan suara tidak valid."})
        RecommendationVote.objects.update_or_create(
            recommendation=item, user=request.user, defaults={"value": value},
        )
        return item_response(request.user, pk)

    @transaction.atomic
    def delete(self, request, pk):
        item = self.target(pk, request.user)
        RecommendationVote.objects.filter(recommendation=item, user=request.user).delete()
        return item_response(request.user, pk)


def eligible_sources():
    return Product.objects.filter(is_active=True).exclude(category="")


class ProductList(RecommendationAPIView):
    def get(self, request):
        params = request.query_params
        products = eligible_sources().order_by("product_name", "pk")
        if "source_product" in params:
            try:
                pk = int(params["source_product"])
            except ValueError:
                raise ValidationError({"source_product": "ID produk tidak valid."})
            source = get_object_or_404(products, pk=pk)
            products = replacement_candidates(source).exclude(
                pk__in=source.outgoing_recommendations.values("replacement_product_id"),
            )
        query = params.get("q", "").strip()
        if query:
            products = products.filter(Q(product_name__icontains=query) | Q(brand__icontains=query))
        return paginated(products, params, RecommendationProductSerializer)
