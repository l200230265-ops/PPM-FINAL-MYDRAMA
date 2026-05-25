import json

from django.conf import settings
from django.db.models import Min
from rest_framework import serializers

from .models import Drama, DramaCast, Genre, Person, UserDrama
from .services.tmdb import poster_url


class CastMemberSerializer(serializers.Serializer):
    name = serializers.CharField()
    photo_url = serializers.CharField(allow_blank=True)


class DramaListSerializer(serializers.ModelSerializer):
    id = serializers.CharField(source='pk', read_only=True)
    genres = serializers.SlugRelatedField(many=True, read_only=True, slug_field='name')
    tags = serializers.ListField(child=serializers.CharField(), read_only=True)
    poster_url = serializers.SerializerMethodField()
    primary_genre = serializers.SerializerMethodField()
    is_favorite = serializers.SerializerMethodField()
    is_in_my_list = serializers.SerializerMethodField()

    class Meta:
        model = Drama
        fields = [
            'id',
            'title',
            'year',
            'rating',
            'genres',
            'tags',
            'synopsis',
            'poster_url',
            'primary_genre',
            'is_favorite',
            'is_in_my_list',
        ]

    def get_poster_url(self, obj: Drama) -> str:
        if obj.poster_image:
            request = self.context.get('request')
            if request:
                return request.build_absolute_uri(obj.poster_image.url)
            return obj.poster_image.url
        return poster_url(obj.poster_path, request=self.context.get('request'))

    def get_primary_genre(self, obj: Drama) -> str:
        first = obj.genres.first()
        return first.name if first else ''

    def _user_state(self, obj: Drama) -> UserDrama | None:
        cache = self.context.get('user_states')
        if cache is not None:
            return cache.get(obj.pk)
        request = self.context.get('request')
        if request and request.user.is_authenticated:
            return UserDrama.objects.filter(user=request.user, drama=obj).first()
        return None

    def get_is_favorite(self, obj: Drama) -> bool:
        state = self._user_state(obj)
        if state is not None:
            return state.is_favorite
        return str(obj.pk) in self.context.get('favorite_ids', set())

    def get_is_in_my_list(self, obj: Drama) -> bool:
        state = self._user_state(obj)
        if state is not None:
            return state.is_in_my_list
        return str(obj.pk) in self.context.get('my_list_ids', set())


class DramaDetailSerializer(DramaListSerializer):
    main_cast = serializers.SerializerMethodField()

    class Meta(DramaListSerializer.Meta):
        fields = DramaListSerializer.Meta.fields + [
            'main_cast',
            'status',
            'is_ongoing',
        ]

    def get_main_cast(self, obj: Drama) -> list[dict]:
        entries = obj.cast_entries.select_related('person').order_by('cast_order')[
            : settings.MAIN_CAST_LIMIT
        ]
        return [
            {
                'name': entry.person.name,
                'photo_url': poster_url(entry.person.profile_path),
            }
            for entry in entries
        ]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Genre
        fields = ['id', 'name']


def _next_manual_tmdb_id() -> int:
    minimum = Drama.objects.filter(tmdb_id__lt=0).aggregate(m=Min('tmdb_id'))['m']
    return (minimum or 0) - 1


def _next_manual_person_id() -> int:
    minimum = Person.objects.filter(tmdb_id__lt=0).aggregate(m=Min('tmdb_id'))['m']
    return (minimum or 0) - 1


def _next_manual_genre_id() -> int:
    minimum = Genre.objects.filter(tmdb_id__lt=0).aggregate(m=Min('tmdb_id'))['m']
    return (minimum or 0) - 1


class DramaWriteSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    year = serializers.IntegerField(min_value=1900, max_value=2100)
    rating = serializers.FloatField(min_value=0, max_value=10)
    synopsis = serializers.CharField(allow_blank=True, default='')
    poster = serializers.ImageField(required=False, allow_null=True)

    def _parse_main_cast(self, data) -> list:
        raw = data.get('main_cast', [])
        if isinstance(raw, str):
            try:
                raw = json.loads(raw) if raw else []
            except json.JSONDecodeError:
                raw = []
        if not isinstance(raw, list):
            return []
        result = []
        for item in raw:
            name = (item.get('name') if isinstance(item, dict) else str(item)).strip()
            if name:
                result.append({'name': name})
        return result

    def _parse_genres(self, data) -> list:
        raw = data.get('genres', [])
        if isinstance(raw, str):
            try:
                raw = json.loads(raw) if raw else []
            except json.JSONDecodeError:
                raw = [g.strip() for g in raw.split(',') if g.strip()]
        cleaned = [str(g).strip() for g in raw if str(g).strip()]
        if not cleaned:
            raise serializers.ValidationError({'genres': 'Minimal satu genre.'})
        return cleaned

    def _parse_tags(self, data) -> list:
        raw = data.get('tags', [])
        if isinstance(raw, str):
            try:
                raw = json.loads(raw) if raw else []
            except json.JSONDecodeError:
                raw = [t.strip() for t in raw.split(',') if t.strip()]
        if not isinstance(raw, list):
            return []
        return [str(t).strip() for t in raw if str(t).strip()]

    def create(self, validated_data):
        request = self.context['request']
        data = request.data
        genres = self._parse_genres(data)
        tags = self._parse_tags(data)
        main_cast = self._parse_main_cast(data)
        poster = validated_data.pop('poster', None) or request.FILES.get('poster')

        drama = Drama.objects.create(
            tmdb_id=_next_manual_tmdb_id(),
            title=validated_data['title'],
            year=validated_data['year'],
            rating=validated_data['rating'],
            synopsis=validated_data.get('synopsis', ''),
            tags=tags,
            is_manual=True,
            poster_image=poster,
        )
        self._set_genres(drama, genres)
        self._set_cast(drama, main_cast)
        return drama

    def update(self, instance: Drama, validated_data):
        request = self.context['request']
        data = request.data

        instance.title = validated_data.get('title', instance.title)
        instance.year = validated_data.get('year', instance.year)
        instance.rating = validated_data.get('rating', instance.rating)
        instance.synopsis = validated_data.get('synopsis', instance.synopsis)

        if 'tags' in data or 'tags' in validated_data:
            instance.tags = self._parse_tags(data)

        if 'genres' in data:
            self._set_genres(instance, self._parse_genres(data))

        poster = validated_data.pop('poster', None) or request.FILES.get('poster')
        if poster:
            if instance.poster_image:
                instance.poster_image.delete(save=False)
            instance.poster_image = poster
            instance.poster_path = ''

        if 'main_cast' in data:
            self._set_cast(instance, self._parse_main_cast(data))

        instance.save()
        return instance

    def _set_genres(self, drama: Drama, genre_names: list[str]) -> None:
        genre_ids = []
        for name in genre_names:
            genre = Genre.objects.filter(name__iexact=name).first()
            if not genre:
                genre = Genre.objects.create(
                    tmdb_id=_next_manual_genre_id(),
                    name=name,
                )
            genre_ids.append(genre.pk)
        drama.genres.set(genre_ids)

    def validate(self, attrs):
        request = self.context['request']
        if self.instance is None:
            poster = attrs.get('poster') or request.FILES.get('poster')
            if not poster:
                raise serializers.ValidationError(
                    {'poster': 'Poster wajib diupload.'}
                )
        return attrs

    def _set_cast(self, drama: Drama, cast_list: list[dict]) -> None:
        DramaCast.objects.filter(drama=drama).delete()
        for order, entry in enumerate(cast_list):
            person = Person.objects.create(
                tmdb_id=_next_manual_person_id(),
                name=entry['name'],
                profile_path='',
            )
            DramaCast.objects.create(
                drama=drama,
                person=person,
                character_name='',
                cast_order=order,
            )
