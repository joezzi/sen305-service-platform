from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from requests_app.models import Category, Comment, ServiceRequest


class ServiceRequestApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.owner = User.objects.create_user("owner", password="pass12345")
        self.other = User.objects.create_user("other", password="pass12345")
        self.staff = User.objects.create_user(
            "staff", password="pass12345", is_staff=True
        )
        self.category = Category.objects.create(name="ICT Support", is_active=True)
        self.item = ServiceRequest.objects.create(
            requester=self.owner,
            category=self.category,
            title="Laboratory computer cannot start",
            description="The workstation has no power indication.",
            location="Software Laboratory",
            priority=3,
        )
        self.list_url = reverse("service-request-list")
        self.detail_url = reverse("service-request-detail", args=[self.item.id])

    def test_anonymous_user_cannot_list_requests(self):
        response = self.client.get(self.list_url)
        self.assertIn(response.status_code, {
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        })

    def test_owner_can_retrieve_request(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(self.item.id))

    def test_other_requester_receives_not_found(self):
        self.client.force_authenticate(self.other)
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_create_ignores_server_owned_fields(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(self.list_url, {
            "category": self.category.id,
            "title": "Projector loses signal repeatedly",
            "description": "HDMI signal disappears after ten minutes.",
            "location": "Room B12",
            "priority": 2,
            "requester": self.other.id,
            "status": ServiceRequest.Status.RESOLVED,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        created = ServiceRequest.objects.get(id=response.data["id"])
        self.assertEqual(created.requester, self.owner)
        self.assertEqual(created.status, ServiceRequest.Status.OPEN)

    def test_owner_can_add_comment(self):
        self.client.force_authenticate(self.owner)
        url = reverse("service-request-add-comment", args=[self.item.id])
        response = self.client.post(url, {"body": "Cable checked."}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        comment = Comment.objects.get(service_request=self.item)
        self.assertEqual(comment.author, self.owner)

    def test_list_contains_only_current_user_items(self):
        ServiceRequest.objects.create(
            requester=self.other,
            category=self.category,
            title="Other user request record",
            description="This record must not appear for the owner.",
            location="Room C10",
            priority=1,
        )
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.list_url)
        returned_ids = {row["id"] for row in response.data["results"]}
        self.assertIn(str(self.item.id), returned_ids)
        self.assertEqual(len(returned_ids), 1)

    def test_status_filter(self):
        self.client.force_authenticate(self.owner)
        response = self.client.get(self.list_url, {"status": ServiceRequest.Status.OPEN})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(all(row["status"] == ServiceRequest.Status.OPEN for row in response.data["results"]))

    def test_category_list_returns_only_active_ordered_by_name(self):
        Category.objects.create(name="Plumbing", is_active=True)
        Category.objects.create(name="Archived Cat", is_active=False)
        self.client.force_authenticate(self.owner)
        url = reverse("category-list")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = [row["name"] for row in response.data["results"]]
        self.assertEqual(names, ["ICT Support", "Plumbing"])

    def test_category_post_not_allowed(self):
        self.client.force_authenticate(self.owner)
        url = reverse("category-list")
        response = self.client.post(url, {"name": "New Category"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_summary_counts_scoped_for_requester(self):
        ServiceRequest.objects.create(
            requester=self.owner,
            category=self.category,
            title="Second open request from owner",
            description="Another open issue reported by owner.",
            location="Lab 3",
            priority=2,
            status=ServiceRequest.Status.ASSIGNED,
        )
        ServiceRequest.objects.create(
            requester=self.other,
            category=self.category,
            title="Other user request excluded from owner summary",
            description="Must not appear in owner summary counts.",
            location="Lab 4",
            priority=1,
            status=ServiceRequest.Status.IN_PROGRESS,
        )
        self.client.force_authenticate(self.owner)
        url = reverse("service-request-summary")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data,
            {
                "total": 2,
                "open": 1,
                "assigned": 1,
                "in_progress": 0,
                "resolved": 0,
                "closed": 0,
            },
        )

    def test_summary_counts_include_all_requests_for_staff(self):
        ServiceRequest.objects.create(
            requester=self.other,
            category=self.category,
            title="Other user assigned request",
            description="Visible in staff summary counts.",
            location="Lab 5",
            priority=2,
            status=ServiceRequest.Status.ASSIGNED,
        )
        self.client.force_authenticate(self.staff)
        url = reverse("service-request-summary")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data,
            {
                "total": 2,
                "open": 1,
                "assigned": 1,
                "in_progress": 0,
                "resolved": 0,
                "closed": 0,
            },
        )
    
    def test_staff_can_add_internal_comment_and_see_it(self):
        self.client.force_authenticate(self.staff)
        url = reverse("service-request-internal-comments", args=[self.item.id])
        response = self.client.post(
            url,
            {"body": "Internal hardware check note."},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        comment = Comment.objects.get(id=response.data["id"])
        self.assertEqual(comment.author, self.staff)
        self.assertTrue(comment.is_internal)

        detail_response = self.client.get(self.detail_url)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        comment_ids = {c["id"] for c in detail_response.data["comments"]}
        self.assertIn(comment.id, comment_ids)

    def test_requester_cannot_add_internal_comment_and_does_not_see_it(self):
        Comment.objects.create(
            service_request=self.item,
            author=self.staff,
            body="Hidden staff-only note.",
            is_internal=True,
        )
        self.client.force_authenticate(self.owner)
        url = reverse("service-request-internal-comments", args=[self.item.id])
        response = self.client.post(
            url,
            {"body": "Unauthorized internal note."},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        detail_response = self.client.get(self.detail_url)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["comments"], [])

    def test_jwt_bearer_token_authenticates_list_request(self):
        token_url = reverse("token_obtain_pair")
        token_response = self.client.post(
            token_url,
            {"username": "owner", "password": "pass12345"},
            format="json",
        )
        self.assertEqual(token_response.status_code, status.HTTP_200_OK)
        access_token = token_response.data["access"]

        response = self.client.get(
            self.list_url,
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_invalid_jwt_bearer_token_is_rejected(self):
        response = self.client.get(
            self.list_url,
            HTTP_AUTHORIZATION="Bearer invalid.token.value",
        )
        self.assertIn(
            response.status_code,
            {status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN},
        )