"""
Cisco ISE ERS API - InternalUser 제어 샘플
============================================
지원 버전: ISE 2.x / 3.x
PATCH 메소드: ISE 3.2 이상 필요

참고 문서:
- https://developer.cisco.com/docs/identity-services-engine/latest/
- RFC 7231 (PUT), RFC 5789 (PATCH)
"""

import requests
import json
import urllib3
from typing import Optional

# SSL 경고 억제 (Lab 환경용, 운영 환경에서는 verify=True 사용)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


# ────────────────────────────────────────────
# 설정
# ────────────────────────────────────────────

class ISEConfig:
    """ISE 연결 설정"""
    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        verify_ssl: bool = False,
        use_api_gateway: bool = True,  # ISE 3.1+ 권장
    ):
        self.host = host
        self.username = username
        self.password = password
        self.verify_ssl = verify_ssl

        # ISE 3.1+: API Gateway (port 443)
        # ISE 3.0-: ERS 직접 (port 9060)
        if use_api_gateway:
            self.base_url = f"https://{host}/ers/config"
        else:
            self.base_url = f"https://{host}:9060/ers/config"


# ────────────────────────────────────────────
# ERS Client
# ────────────────────────────────────────────

class ISEInternalUserClient:
    """
    ISE ERS API - InternalUser CRUD 클라이언트

    인증 방식: Basic Authentication (RFC 7617)
    참고: https://developer.cisco.com/docs/identity-services-engine/latest/authentication/
    """

    def __init__(self, config: ISEConfig):
        self.config = config
        self.session = requests.Session()
        self.session.auth = (config.username, config.password)
        self.session.verify = config.verify_ssl
        self.session.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

    def _url(self, path: str = "") -> str:
        return f"{self.config.base_url}/internaluser{path}"

    def _handle_response(self, resp: requests.Response) -> dict:
        """응답 처리 및 에러 핸들링"""
        try:
            resp.raise_for_status()
        except requests.HTTPError as e:
            error_body = {}
            try:
                error_body = resp.json()
            except Exception:
                pass
            raise RuntimeError(
                f"HTTP {resp.status_code}: {e}\n"
                f"Response: {json.dumps(error_body, indent=2)}"
            )

        if resp.content:
            return resp.json()
        return {}


    # ── GET ──────────────────────────────────

    def get_all(self, page: int = 1, size: int = 20) -> dict:
        """
        전체 InternalUser 목록 조회
        GET /ers/config/internaluser

        Args:
            page: 페이지 번호 (기본 1)
            size: 페이지당 결과 수 (기본 20, 최대 100)
        """
        resp = self.session.get(
            self._url(),
            params={"page": page, "size": size},
        )
        return self._handle_response(resp)

    def get_by_id(self, user_id: str) -> dict:
        """
        ID로 InternalUser 조회
        GET /ers/config/internaluser/{id}
        """
        resp = self.session.get(self._url(f"/{user_id}"))
        return self._handle_response(resp)

    def get_by_name(self, name: str) -> dict:
        """
        이름으로 InternalUser 조회
        GET /ers/config/internaluser/name/{name}

        Note: password 필드는 항상 '*******'로 마스킹됨
        """
        resp = self.session.get(self._url(f"/name/{name}"))
        return self._handle_response(resp)


    # ── POST ─────────────────────────────────

    def create(
        self,
        name: str,
        password: str,
        enabled: bool = True,
        change_password: bool = False,
        email: Optional[str] = None,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        description: Optional[str] = None,
        identity_groups: Optional[str] = None,
        expiry_date: Optional[str] = None,
        custom_attributes: Optional[dict] = None,
    ) -> str:
        """
        InternalUser 생성
        POST /ers/config/internaluser

        Args:
            name            : 사용자명 (필수)
            password        : 비밀번호 (필수)
            enabled         : 계정 활성화 여부
            change_password : 다음 로그인 시 비밀번호 변경 강제
            email           : 이메일
            first_name      : 이름
            last_name       : 성
            description     : 설명
            identity_groups : 소속 그룹 UUID (복수 시 콤마 구분)
            expiry_date     : 만료일 (YYYY-MM-DD)
            custom_attributes: 사용자 정의 속성 dict

        Returns:
            생성된 사용자의 ID (UUID)
        """
        body: dict = {
            "InternalUser": {
                "name": name,
                "password": password,
                "enabled": enabled,
                "changePassword": change_password,
                "expiryDateEnabled": expiry_date is not None,
                "customAttributes": custom_attributes or {},
                "passwordIDStore": "Internal Users",
            }
        }

        user = body["InternalUser"]
        if email:
            user["email"] = email
        if first_name:
            user["firstName"] = first_name
        if last_name:
            user["lastName"] = last_name
        if description:
            user["description"] = description
        if identity_groups:
            user["identityGroups"] = identity_groups
        if expiry_date:
            user["expiryDate"] = expiry_date

        resp = self.session.post(self._url(), json=body)
        self._handle_response(resp)

        # 생성된 리소스 ID는 Location 헤더에서 추출
        # 예: https://ise/ers/config/internaluser/{uuid}
        location = resp.headers.get("Location", "")
        user_id = location.rstrip("/").split("/")[-1]
        return user_id


    # ── PUT ──────────────────────────────────

    def update_by_name(self, name: str, user_data: dict) -> dict:
        """
        이름으로 InternalUser 전체 교체 (PUT)
        PUT /ers/config/internaluser/name/{name}

        RFC 7231: 리소스 전체를 body로 교체
        → 누락 필드는 초기화될 수 있으므로
          반드시 get_by_name()으로 현재 상태를 조회 후 사용 권장

        Args:
            name      : 사용자명
            user_data : 전체 InternalUser 필드 dict
        """
        body = {"InternalUser": user_data}
        resp = self.session.put(self._url(f"/name/{name}"), json=body)
        return self._handle_response(resp)


    # ── PATCH ────────────────────────────────

    def patch_by_name(self, name: str, updates: dict) -> dict:
        """
        이름으로 InternalUser 부분 수정 (PATCH)
        PATCH /ers/config/internaluser/name/{name}

        RFC 5789: 포함된 필드만 업데이트, 나머지는 기존 값 유지
        ISE 3.2+ 필요

        Args:
            name    : 사용자명
            updates : 변경할 필드만 포함한 dict
        """
        body = {
            "InternalUser": {
                "name": name,
                **updates,
            }
        }
        resp = self.session.patch(self._url(f"/name/{name}"), json=body)
        return self._handle_response(resp)


    # ── DELETE ───────────────────────────────

    def delete_by_name(self, name: str) -> None:
        """
        이름으로 InternalUser 삭제
        DELETE /ers/config/internaluser/name/{name}
        """
        resp = self.session.delete(self._url(f"/name/{name}"))
        self._handle_response(resp)

# ────────────────────────────────────────────
# Identity Group Client
# ────────────────────────────────────────────
 
class ISEIdentityGroupClient:
    """
    ISE ERS API - Identity Group 조회 클라이언트
 
    Endpoint: /ers/config/identitygroup
    참고: https://developer.cisco.com/docs/identity-services-engine/latest/identitygroup/
    """
 
    def __init__(self, config: ISEConfig):
        self.config = config
        self.session = requests.Session()
        self.session.auth = (config.username, config.password)
        self.session.verify = config.verify_ssl
        self.session.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
 
    def _url(self, path: str = "") -> str:
        return f"{self.config.base_url}/identitygroup{path}"
 
    def _handle_response(self, resp: requests.Response) -> dict:
        try:
            resp.raise_for_status()
        except requests.HTTPError as e:
            error_body = {}
            try:
                error_body = resp.json()
            except Exception:
                pass
            raise RuntimeError(
                f"HTTP {resp.status_code}: {e}\n"
                f"Response: {json.dumps(error_body, indent=2)}"
            )
        if resp.content:
            return resp.json()
        return {}
 
    def get_all(self, page: int = 1, size: int = 100) -> dict:
        """
        전체 Identity Group 목록 조회
        GET /ers/config/identitygroup
 
        Args:
            page: 페이지 번호 (기본 1)
            size: 페이지당 결과 수 (기본 100)
 
        Returns:
            {
              "SearchResult": {
                "total": 5,
                "resources": [
                  { "id": "uuid", "name": "Employee", "description": "..." },
                  ...
                ]
              }
            }
        """
        resp = self.session.get(
            self._url(),
            params={"page": page, "size": size},
        )
        return self._handle_response(resp)
 
    def get_id_by_name(self, name: str) -> str:
        """
        그룹명으로 Identity Group ID(UUID) 조회
        GET /ers/config/identitygroup/name/{name}
 
        Args:
            name: Identity Group 이름 (대소문자 구분)
 
        Returns:
            그룹 UUID 문자열
 
        Raises:
            RuntimeError: 그룹이 존재하지 않거나 HTTP 에러 발생 시
        """
        resp = self.session.get(self._url(f"/name/{name}"))
        data = self._handle_response(resp)
        return data["IdentityGroup"]["id"]
 
    def get_by_name(self, name: str) -> dict:
        """
        그룹명으로 Identity Group 전체 정보 조회
        GET /ers/config/identitygroup/name/{name}
 
        Returns:
            {
              "IdentityGroup": {
                "id": "uuid",
                "name": "Employee",
                "description": "...",
                "parent": "NAC Group:NAC:IdentityGroups:User Identity Groups"
              }
            }
        """
        resp = self.session.get(self._url(f"/name/{name}"))
        return self._handle_response(resp)
 
    def get_by_id(self, group_id: str) -> dict:
        """
        ID로 Identity Group 조회
        GET /ers/config/identitygroup/{id}
        """
        resp = self.session.get(self._url(f"/{group_id}"))
        return self._handle_response(resp)
 
    def get_name_to_id_map(self) -> dict:
        """
        전체 그룹의 name → id 매핑 dict 반환
        (페이징 자동 처리)
 
        Returns:
            { "Employee": "uuid-...", "Contractor": "uuid-...", ... }
        """
        result = {}
        page = 1
        size = 100
 
        while True:
            data = self.get_all(page=page, size=size)
            resources = data.get("SearchResult", {}).get("resources", [])
 
            for group in resources:
                result[group["name"]] = group["id"]
 
            total = data.get("SearchResult", {}).get("total", 0)
            if page * size >= total:
                break
            page += 1
 
        return result


# ────────────────────────────────────────────
# 사용 예시
# ────────────────────────────────────────────

def main():
    # 연결 설정
    config = ISEConfig(
        host="10.129.223.25",
        username="admin",
        password="C2sco12345",
        verify_ssl=False,       # 운영: True + CA 인증서 경로 지정
        use_api_gateway=True,   # ISE 3.1+: True / ISE 3.0-: False
    )

    client = ISEInternalUserClient(config)
    gclient = ISEIdentityGroupClient(config)

    # # ── !. GROUP 이름으로 조회 ────────────────────
    # print("\n=== GROUP 조회 ===")
    # group = gclient.get_by_name("TEST")
    # print(json.dumps(group, indent=2))


    # ── 1. 사용자 생성 ──────────────────────
    # print("=== 사용자 생성 ===")
    # user_id = client.create(
    #     name="jerry.park3",
    #     password="P@ssw0rd123!",
    #     # enabled=True,
    #     # change_password=False,
    #     # email="jerry.park2@example.com",
    #     # first_name="Jerry",
    #     # last_name="Park",
    #     # description="ISE ERS API 테스트 계정",
    #     # identity_groups="ad5fbb10-6e2a-11f1-9fd9-2a04dcff4d58",  # UUID
    #     # expiry_date="2026-12-31",
    #     # daysForPasswordExpiration=90,
    # )
    # print(f"생성된 사용자 ID: {user_id}")

    # ── 2. 이름으로 조회 ────────────────────
    print("\n=== 사용자 조회 ===")
    user = client.get_by_name("jerry.park3")
    print(json.dumps(user, indent=2))

    # # ── 3. PATCH - 부분 수정 (ISE 3.2+) ────
    # print("\n=== PATCH: 이메일 및 계정 비활성화 ===")
    # result = client.patch_by_name("test2", {
    #     "email": "jerry.new@example.com",
    #     "enabled": False,
    #     "description": "PATCH로 업데이트됨",
    #     "daysForPasswordExpiration": 90
    # })
    # print(json.dumps(result, indent=2))

    # # ── 4. PUT - 전체 교체 ──────────────────
    # # PUT 사용 시 권장 패턴: 먼저 GET으로 현재 상태 조회 후 수정
    # print("\n=== PUT: 전체 교체 (GET 선조회 패턴) ===")
    # # current = client.get_by_name("admin11")
    # # current_user = current["InternalUser"]
    # current_user = dict()

    # # 변경할 필드만 수정
    # current_user["name"] = "jerry.park"
    # current_user["description"] = "PUT으로 업데이트됨4"
    # current_user["daysForPasswordExpiration"] = "50"
    # current_user["password"] = "root"  # PUT은 password 필드 필요
    # current_user["enablePassword"] = "cisco123!"  
    # # dummy = current_user.pop("password")

    # result = client.update_by_name("jerry.park", current_user)
    # print(json.dumps(result, indent=2))

    # # ── 5. 전체 목록 조회 ───────────────────
    # print("\n=== 전체 사용자 목록 ===")
    # all_users = client.get_all(page=1, size=10)
    # total = all_users.get("SearchResult", {}).get("total", 0)
    # print(f"총 사용자 수: {total}")

    # # ── 6. 삭제 ─────────────────────────────
    # print("\n=== 사용자 삭제 ===")
    # client.delete_by_name("test")
    # print("test 삭제 완료")


if __name__ == "__main__":
    main()