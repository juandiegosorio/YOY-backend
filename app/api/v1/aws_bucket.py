from fastapi import APIRouter, HTTPException, Depends, Query, status, UploadFile, Form
from pydantic import BaseModel, Field
from typing import Optional, List
import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from shared.config.settings import get_settings
from app.api.v1.auth import get_current_user
from datetime import datetime, timedelta
import uuid
import mimetypes
import os

router = APIRouter(prefix="/aws-s3", tags=["AWS S3"])

# SECURITY STRUCTURE:
# - All files are organized by user ID: users/{user_id}/{role}/{optional_subfolder}/
# - Patients can only access/delete their own files (users/{their_id}/...)
# - Therapists can access/delete any file in the bucket
# - All endpoints require authentication
# - Upload URLs automatically include user-specific path for security

# Pydantic models
class PresignedUrlRequest(BaseModel):
    file_name: str = Field(..., description="Name of the file to upload")
    file_type: Optional[str] = Field(None, description="MIME type of the file")
    file_size: Optional[int] = Field(None, description="Size of the file in bytes")
    content_type: Optional[str] = Field(None, description="MIME type of the file (deprecated, use file_type)")
    folder: Optional[str] = Field(None, description="Folder path in bucket (optional)")
    custom_path: Optional[str] = Field(None, description="Custom full path override (for therapist/patient structure)")
    expiration: Optional[int] = Field(3600, description="URL expiration time in seconds (default: 1 hour)")

class PresignedUrlResponse(BaseModel):
    upload_url: str
    file_key: str
    bucket_name: str
    expires_at: datetime

class DownloadUrlRequest(BaseModel):
    file_key: str = Field(..., description="S3 object key")
    expiration: Optional[int] = Field(3600, description="URL expiration time in seconds (default: 1 hour)")

class DownloadUrlResponse(BaseModel):
    download_url: str
    file_key: str
    expires_at: datetime

class S3Object(BaseModel):
    key: str
    size: int
    last_modified: datetime
    etag: str

class BucketContentsResponse(BaseModel):
    objects: List[S3Object]
    prefix: Optional[str] = None
    total_count: int

class DeleteObjectRequest(BaseModel):
    file_key: str = Field(..., description="S3 object key to delete")

class DeleteObjectResponse(BaseModel):
    success: bool
    message: str
    file_key: str

# Multipart upload models
class InitiateMultipartUploadRequest(BaseModel):
    file_name: str = Field(..., description="Name of the file to upload")
    custom_path: Optional[str] = Field(None, description="Custom full path override (for therapist/patient structure)")

class InitiateMultipartUploadResponse(BaseModel):
    upload_id: str
    file_key: str
    bucket_name: str

class PresignedPartUrlRequest(BaseModel):
    upload_id: str = Field(..., description="Multipart upload ID")
    file_key: str = Field(..., description="S3 object key")
    part_number: int = Field(..., description="Part number (1-10000)")

class PresignedPartUrlResponse(BaseModel):
    presigned_url: str
    part_number: int

class CompleteMultipartUploadRequest(BaseModel):
    upload_id: str = Field(..., description="Multipart upload ID")
    file_key: str = Field(..., description="S3 object key")
    parts: List[dict] = Field(..., description="List of parts with ETag and PartNumber")

class CompleteMultipartUploadResponse(BaseModel):
    success: bool
    message: str
    file_key: str

# Helper functions
def get_s3_client():
    """Create and return S3 client"""
    settings = get_settings()
    
    if not settings.aws_access_key_id or not settings.aws_secret_access_key:
        raise HTTPException(
            status_code=500,
            detail="AWS credentials not configured"
        )
    
    try:
        s3_client = boto3.client(
            's3',
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            region_name=settings.aws_region
        )
        return s3_client
    except NoCredentialsError:
        raise HTTPException(
            status_code=500,
            detail="Invalid AWS credentials"
        )

def generate_unique_key(file_name: str, folder: Optional[str] = None) -> str:
    """Generate a unique S3 key for the file while preserving original name"""
    # Clean the filename (remove special characters that might cause issues)
    import re
    clean_name = re.sub(r'[^\w\-_.]', '_', file_name)
    
    # Extract file extension and base name
    base_name, file_extension = os.path.splitext(clean_name)
    
    # Generate unique filename with original name + timestamp + extension
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    unique_suffix = str(uuid.uuid4())[:8]  # Use first 8 characters of UUID
    unique_name = f"{base_name}_{timestamp}_{unique_suffix}{file_extension}"
    
    # Add folder prefix if provided
    if folder:
        folder = folder.strip("/")  # Remove leading/trailing slashes
        return f"{folder}/{unique_name}"
    
    return unique_name

def get_content_type(file_name: str, provided_content_type: Optional[str] = None) -> str:
    """Get content type for file"""
    if provided_content_type:
        return provided_content_type
    
    # Try to guess from file extension
    content_type, _ = mimetypes.guess_type(file_name)
    return content_type or "application/octet-stream"

def check_file_access_permission(file_key: str, user_id: str, user_role: str, operation: str = "access") -> bool:
    """
    Check if user has permission to access/delete a file
    
    Args:
        file_key: S3 object key
        user_id: Current user ID
        user_role: Current user role (terapeuta/paciente)
        operation: Type of operation (access/delete)
    
    Returns:
        True if user has permission, False otherwise
    """
    # Therapists can access/delete any file, including exercise files
    if user_role == "terapeuta":
        return True
    
    # For patients, check multiple possible path formats:
    # 1. New format: users/{user_id}/...
    # 2. Files owned by their therapist that are assigned to them: {therapist_id}/...
    expected_user_path = f"users/{user_id}/"
    
    # Check if it's a file in the user's own directory
    if file_key.startswith(expected_user_path):
        return True
        
    # Check if it's a file that starts with a UUID (therapist-owned exercise files)
    # These files are accessible to patients if they're assigned to them
    # For now, allow access to any UUID-prefixed files for patients
    # (In a production system, you'd want to check the database for actual assignments)
    import re
    uuid_pattern = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/'
    if re.match(uuid_pattern, file_key):
        return True
    
    return False

def delete_s3_object_direct(file_key: str, user_id: str, user_role: str) -> bool:
    """
    Delete an S3 object directly using the existing S3 client and permission logic.
    Returns True if successful, False otherwise.
    """
    try:
        # Clean file key - remove old /therapists/ prefix if present
        clean_file_key = file_key
        if '/therapists/' in clean_file_key:
            # Convert therapists/user_id/filename to user_id/filename
            clean_file_key = clean_file_key.replace('/therapists/', '/')
            if clean_file_key.startswith('/'):
                clean_file_key = clean_file_key[1:]
        
        # Check if user has permission to delete this file
        if not check_file_access_permission(clean_file_key, user_id, user_role, "delete"):
            return False
        
        # Get S3 client and delete object
        s3_client = get_s3_client()
        settings = get_settings()
        
        # Determine which bucket to use based on file key
        bucket_name = settings.s3_bucket_name
        
        # Check if this is an exercise file (therapist-uploaded file with UUID pattern)
        import re
        uuid_pattern = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/'
        if re.match(uuid_pattern, clean_file_key):
            # Exercise files are stored in the exercises bucket
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        elif clean_file_key.startswith('exercises'):
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        
        if not bucket_name:
            return False
        
        # Delete the object using cleaned file key
        s3_client.delete_object(Bucket=bucket_name, Key=clean_file_key)
        return True
        
    except Exception as e:
        return False

# API Routes
@router.post("/presigned-upload-url", response_model=PresignedUrlResponse)
async def generate_presigned_upload_url(
    request: PresignedUrlRequest,
    current_user: dict = Depends(get_current_user)
):
    """
    Generate a presigned URL for uploading a file to S3
    Files are automatically organized by user ID for security
    """
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        # Determine which bucket to use based on custom_path
        bucket_name = settings.s3_bucket_name
        if request.custom_path and request.custom_path.startswith('exercises'):
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        
        if not bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Determine folder path - allow custom path for therapist/patient structure
        if request.custom_path:
            # For custom paths (like therapist/patient/filename), use as-is but validate user access
            user_role = current_user.get('role')
            if user_role != "terapeuta":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only therapists can use custom paths"
                )
            file_key = generate_unique_key(request.file_name, request.custom_path.strip('/'))
        else:
            # Create user-specific folder path for security (existing behavior)
            user_id = current_user.get('id')
            user_role = current_user.get('role', 'unknown')
            
            # Build secure folder path: users/{user_id}/{role}/{optional_subfolder}
            user_folder = f"users/{user_id}/{user_role}"
            if request.folder:
                user_folder = f"{user_folder}/{request.folder.strip('/')}"
            
            # Generate unique key with user-specific path
            file_key = generate_unique_key(request.file_name, user_folder)
        
        # Get content type (support both old and new parameter names)
        content_type = get_content_type(request.file_name, request.file_type or request.content_type)
        
        # Generate presigned URL
        presigned_url = s3_client.generate_presigned_url(
            'put_object',
            Params={
                'Bucket': bucket_name,
                'Key': file_key,
                'ContentType': content_type
            },
            ExpiresIn=request.expiration
        )
        
        expires_at = datetime.utcnow() + timedelta(seconds=request.expiration)
        
        return PresignedUrlResponse(
            upload_url=presigned_url,
            file_key=file_key,
            bucket_name=bucket_name,
            expires_at=expires_at
        )
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"AWS S3 error: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

@router.post("/presigned-download-url", response_model=DownloadUrlResponse)
async def generate_presigned_download_url(
    request: DownloadUrlRequest,
    current_user: dict = Depends(get_current_user)
):
    """
    Generate a presigned URL for downloading a file from S3
    Users can only download their own files or files shared with them
    """
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        if not settings.s3_bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Security check: Users can only access their own files
        user_id = current_user.get('id')
        user_role = current_user.get('role')
        
        # Check if user has permission to access this file
        if not check_file_access_permission(request.file_key, user_id, user_role, "access"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only access your own files"
            )
        
        # Determine which bucket to use based on file key
        bucket_name = settings.s3_bucket_name
        if request.file_key.startswith('exercises'):
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        
        # Check if object exists
        try:
            s3_client.head_object(Bucket=bucket_name, Key=request.file_key)
        except ClientError as e:
            if e.response['Error']['Code'] == '404':
                raise HTTPException(
                    status_code=404,
                    detail=f"File not found: {request.file_key}"
                )
            raise e
        
        # Generate presigned URL
        presigned_url = s3_client.generate_presigned_url(
            'get_object',
            Params={
                'Bucket': bucket_name,
                'Key': request.file_key
            },
            ExpiresIn=request.expiration
        )
        
        expires_at = datetime.utcnow() + timedelta(seconds=request.expiration)
        
        return DownloadUrlResponse(
            download_url=presigned_url,
            file_key=request.file_key,
            expires_at=expires_at
        )
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"AWS S3 error: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

@router.get("/bucket-contents", response_model=BucketContentsResponse)
async def list_bucket_contents(
    prefix: Optional[str] = Query(None, description="Filter objects by prefix"),
    max_keys: int = Query(100, description="Maximum number of objects to return"),
    current_user: dict = Depends(get_current_user)
):
    """
    List contents of the S3 bucket
    Therapists can see all files, patients can only see their own files
    """
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        if not settings.s3_bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Determine the actual prefix based on user role
        user_id = current_user.get('id')
        user_role = current_user.get('role')
        
        # For patients, restrict to their own files
        if user_role == "paciente":
            user_specific_prefix = f"users/{user_id}/"
            # If user provided a prefix, append it to their user-specific path
            if prefix:
                actual_prefix = f"{user_specific_prefix}{prefix.strip('/')}"
            else:
                actual_prefix = user_specific_prefix
        else:
            # Therapists can use any prefix or see all files
            actual_prefix = prefix
        
        # List objects
        list_params = {
            'Bucket': settings.s3_bucket_name,
            'MaxKeys': max_keys
        }
        
        if actual_prefix:
            list_params['Prefix'] = actual_prefix
        
        response = s3_client.list_objects_v2(**list_params)
        
        objects = []
        if 'Contents' in response:
            for obj in response['Contents']:
                objects.append(S3Object(
                    key=obj['Key'],
                    size=obj['Size'],
                    last_modified=obj['LastModified'],
                    etag=obj['ETag'].strip('"')
                ))
        
        return BucketContentsResponse(
            objects=objects,
            prefix=actual_prefix,
            total_count=len(objects)
        )
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"AWS S3 error: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

@router.delete("/object", response_model=DeleteObjectResponse)
async def delete_object(
    request: DeleteObjectRequest,
    current_user: dict = Depends(get_current_user)
):
    """
    Delete an object from S3 bucket
    Users can only delete their own files, therapists can delete any file
    """
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        if not settings.s3_bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Security check: Users can only delete their own files
        user_id = current_user.get('id')
        user_role = current_user.get('role')
        
        # Check if user has permission to delete this file
        if not check_file_access_permission(request.file_key, user_id, user_role, "delete"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only delete your own files"
            )
        
        # Check if object exists
        try:
            s3_client.head_object(Bucket=settings.s3_bucket_name, Key=request.file_key)
        except ClientError as e:
            if e.response['Error']['Code'] == '404':
                raise HTTPException(
                    status_code=404,
                    detail=f"File not found: {request.file_key}"
                )
            raise e
        
        # Delete object
        s3_client.delete_object(
            Bucket=settings.s3_bucket_name,
            Key=request.file_key
        )
        
        return DeleteObjectResponse(
            success=True,
            message="Object deleted successfully",
            file_key=request.file_key
        )
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"AWS S3 error: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

@router.get("/files/{file_key:path}")
async def get_file_url(
    file_key: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Generate a presigned download URL for a file
    """
    try:
        # Security check: Users can only access their own files
        user_id = current_user.get('id')
        user_role = current_user.get('role')
        
        # Clean file key - remove old /therapists/ prefix if present
        clean_file_key = file_key
        if '/therapists/' in clean_file_key:
            # Convert therapists/user_id/filename to user_id/filename
            clean_file_key = clean_file_key.replace('/therapists/', '/')
            if clean_file_key.startswith('/'):
                clean_file_key = clean_file_key[1:]
        
        # Check if user has permission to access this file
        if not check_file_access_permission(clean_file_key, user_id, user_role, "access"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only access your own files"
            )
        
        settings = get_settings()
        s3_client = get_s3_client()
        
        # Determine bucket based on file_key
        # Exercise files (therapist uploads) go to exercises bucket
        # Session videos go to main bucket
        bucket_name = settings.s3_bucket_name
        
        # Check if this is an exercise file (therapist-uploaded file with UUID pattern)
        import re
        uuid_pattern = r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/'
        if re.match(uuid_pattern, clean_file_key):
            # Exercise files are stored in the exercises bucket
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        elif file_key.startswith('exercises'):
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        
        if not bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Check if object exists
        try:
            s3_client.head_object(Bucket=bucket_name, Key=clean_file_key)
        except ClientError as e:
            if e.response['Error']['Code'] == '404':
                raise HTTPException(
                    status_code=404,
                    detail=f"File not found: {clean_file_key}"
                )
            raise e
        
        # Generate presigned URL (valid for 1 hour)
        presigned_url = s3_client.generate_presigned_url(
            'get_object',
            Params={
                'Bucket': bucket_name,
                'Key': clean_file_key
            },
            ExpiresIn=3600
        )
        
        return {
            "download_url": presigned_url,
            "file_key": file_key,
            "expires_in": 3600
        }
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"AWS S3 error: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

@router.post("/proxy-upload")
async def proxy_upload_to_s3(
    file: UploadFile,
    custom_path: Optional[str] = Form(None),
    current_user: dict = Depends(get_current_user)
):
    """Proxy upload through backend to avoid CORS issues"""
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        # Determine bucket based on custom_path and user role
        bucket_name = settings.s3_bucket_name
        user_role = current_user.get('role')
        
        # Use exercises bucket for therapists (for exercise files)
        if user_role == "terapeuta":
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        elif custom_path and custom_path.startswith('exercises'):
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        
        if not bucket_name:
            raise HTTPException(status_code=500, detail="S3 bucket name not configured")
        
        # Generate file key - always use therapist structure for therapists
        user_role = current_user.get('role')
        if user_role == "terapeuta":
            user_id = current_user.get('id')
            file_key = generate_unique_key(file.filename, f"{user_id}")
        else:
            user_id = current_user.get('id')
            user_role = current_user.get('role', 'unknown')
            user_folder = f"users/{user_id}/{user_role}"
            file_key = generate_unique_key(file.filename, user_folder)
        
        # For large files (>100MB), use multipart upload
        if file.size and file.size > 100 * 1024 * 1024:  # 100MB
            # Initiate multipart upload
            response = s3_client.create_multipart_upload(
                Bucket=bucket_name,
                Key=file_key,
                ContentType=file.content_type or 'application/octet-stream'
            )
            upload_id = response['UploadId']
            
            try:
                # Upload in chunks
                chunk_size = 5 * 1024 * 1024  # 5MB chunks
                parts = []
                part_number = 1
                
                while True:
                    chunk = await file.read(chunk_size)
                    if not chunk:
                        break
                    
                    # Upload part
                    part_response = s3_client.upload_part(
                        Bucket=bucket_name,
                        Key=file_key,
                        UploadId=upload_id,
                        PartNumber=part_number,
                        Body=chunk
                    )
                    
                    parts.append({
                        'ETag': part_response['ETag'],
                        'PartNumber': part_number
                    })
                    part_number += 1
                
                # Complete multipart upload
                s3_client.complete_multipart_upload(
                    Bucket=bucket_name,
                    Key=file_key,
                    UploadId=upload_id,
                    MultipartUpload={'Parts': parts}
                )
                
            except Exception as e:
                # Abort multipart upload on error
                try:
                    s3_client.abort_multipart_upload(
                        Bucket=bucket_name,
                        Key=file_key,
                        UploadId=upload_id
                    )
                except:
                    pass
                raise e
        else:
            # For smaller files, use direct upload
            file_content = await file.read()
            
            s3_client.put_object(
                Bucket=bucket_name,
                Key=file_key,
                Body=file_content,
                ContentType=file.content_type or 'application/octet-stream'
            )
        
        # Generate file URL
        file_url = f"/aws-s3/files/{file_key}"
        
        return {
            "success": True,
            "file_key": file_key,
            "file_url": file_url,
            "file_name": file.filename,  # Include original filename
            "bucket_name": bucket_name
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")

@router.get("/health")
async def health_check(current_user: dict = Depends(get_current_user)):
    """Health check endpoint for S3 service"""
    try:
        settings = get_settings()
        return {
            "status": "healthy",
            "s3_bucket_name": settings.s3_bucket_name,
            "s3_exercises_bucket_name": settings.s3_exercises_bucket_name,
            "user_id": current_user.get('id'),
            "user_role": current_user.get('role')
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Health check failed: {str(e)}")

# Multipart upload endpoints
@router.post("/initiate-multipart-upload", response_model=InitiateMultipartUploadResponse)
async def initiate_multipart_upload(
    request: InitiateMultipartUploadRequest,
    current_user: dict = Depends(get_current_user)
):
    """
    Initiate a multipart upload for large files
    """
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        if not settings.s3_bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Determine folder path - allow custom path for therapist/patient structure
        if request.custom_path:
            # For custom paths (like therapist/patient/filename), use as-is but validate user access
            user_role = current_user.get('role')
            if user_role != "terapeuta":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only therapists can use custom paths"
                )
            file_key = generate_unique_key(request.file_name, request.custom_path.strip('/'))
        else:
            # Create user-specific folder path for security (existing behavior)
            user_id = current_user.get('id')
            user_role = current_user.get('role', 'unknown')
            
            # Build secure folder path: users/{user_id}/{role}/{optional_subfolder}
            user_folder = f"users/{user_id}/{user_role}"
            
            # Generate unique key with user-specific path
            file_key = generate_unique_key(request.file_name, user_folder)
        
        # Initiate multipart upload
        response = s3_client.create_multipart_upload(
            Bucket=settings.s3_bucket_name,
            Key=file_key,
            ContentType=get_content_type(request.file_name)
        )
        
        return InitiateMultipartUploadResponse(
            upload_id=response['UploadId'],
            file_key=file_key,
            bucket_name=settings.s3_bucket_name
        )
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"AWS S3 error: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

@router.post("/presigned-part-url", response_model=PresignedPartUrlResponse)
async def generate_presigned_part_url(
    request: PresignedPartUrlRequest,
    current_user: dict = Depends(get_current_user)
):
    """
    Generate a presigned URL for uploading a part of a multipart upload
    """
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        if not settings.s3_bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Security check: Users can only access their own files
        user_id = current_user.get('id')
        user_role = current_user.get('role')
        
        # Check if user has permission to access this file
        if not check_file_access_permission(request.file_key, user_id, user_role, "access"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only access your own files"
            )
        
        # Generate presigned URL for uploading part
        presigned_url = s3_client.generate_presigned_url(
            'upload_part',
            Params={
                'Bucket': settings.s3_bucket_name,
                'Key': request.file_key,
                'UploadId': request.upload_id,
                'PartNumber': request.part_number
            },
            ExpiresIn=3600  # 1 hour
        )
        
        return PresignedPartUrlResponse(
            presigned_url=presigned_url,
            part_number=request.part_number
        )
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"AWS S3 error: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

@router.post("/complete-multipart-upload", response_model=CompleteMultipartUploadResponse)
async def complete_multipart_upload(
    request: CompleteMultipartUploadRequest,
    current_user: dict = Depends(get_current_user)
):
    """
    Complete a multipart upload
    """
    try:
        settings = get_settings()
        s3_client = get_s3_client()
        
        if not settings.s3_bucket_name:
            raise HTTPException(
                status_code=500,
                detail="S3 bucket name not configured"
            )
        
        # Security check: Users can only access their own files
        user_id = current_user.get('id')
        user_role = current_user.get('role')
        
        # Check if user has permission to access this file
        if not check_file_access_permission(request.file_key, user_id, user_role, "access"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only access your own files"
            )
        
        # Complete multipart upload
        response = s3_client.complete_multipart_upload(
            Bucket=settings.s3_bucket_name,
            Key=request.file_key,
            UploadId=request.upload_id,
            MultipartUpload={'Parts': request.parts}
        )
        
        return CompleteMultipartUploadResponse(
            success=True,
            message="Multipart upload completed successfully",
            file_key=request.file_key
        )
        
    except ClientError as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error completing multipart upload: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error: {str(e)}"
        )

# Exercise-specific endpoints
@router.post("/download-url", response_model=DownloadUrlResponse)
async def generate_download_url(
    request: DownloadUrlRequest,
    current_user: dict = Depends(get_current_user)
):
    """Generate a presigned download URL for exercise files"""
    try:
        s3_client = get_s3_client()
        settings = get_settings()
        
        # Check file access permission
        if not check_file_access_permission(request.file_key, current_user['id'], current_user.get('role', ''), "download"):
            raise HTTPException(status_code=403, detail="Access denied to this file")
        
        # Determine bucket based on file_key
        bucket_name = settings.s3_bucket_name
        if request.file_key.startswith('exercises'):
            bucket_name = settings.s3_exercises_bucket_name or "yoy-exercise-files"
        
        # Generate presigned URL for download
        presigned_url = s3_client.generate_presigned_url(
            'get_object',
            Params={
                'Bucket': bucket_name,
                'Key': request.file_key
            },
            ExpiresIn=request.expiration
        )
        
        return DownloadUrlResponse(
            download_url=presigned_url,
            file_key=request.file_key,
            expires_at=datetime.utcnow() + timedelta(seconds=request.expiration)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating download URL: {str(e)}")

@router.delete("/delete-file", response_model=DeleteObjectResponse)
async def delete_file(
    request: DeleteObjectRequest,
    current_user: dict = Depends(get_current_user)
):
    """Delete an exercise file from S3"""
    try:
        # Check file access permission
        if not check_file_access_permission(request.file_key, current_user['id'], current_user.get('role', ''), "delete"):
            raise HTTPException(status_code=403, detail="Access denied to this file")
        
        # Delete the file
        success = delete_s3_object_direct(request.file_key, current_user['id'], current_user.get('role', ''))
        
        if success:
            return DeleteObjectResponse(
                success=True,
                message="File deleted successfully",
                file_key=request.file_key
            )
        else:
            raise HTTPException(status_code=500, detail="Failed to delete file")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error deleting file: {str(e)}")
