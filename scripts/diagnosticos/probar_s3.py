"""Prueba manual de permisos S3. Sube y lee un objeto de prueba en el bucket configurado por el script; ejecutarlo sí produce escrituras."""


import boto3
from botocore.exceptions import ClientError, NoCredentialsError

# Nombre de tu bucket S3
BUCKET = "aws-academy-segmentacion-comercial"

# Archivo que vamos a crear en S3
ARCHIVO = "pruebas/conexion.txt"

try:
    # Boto3 obtiene las credenciales del rol IAM de EC2
    s3 = boto3.client("s3")

    # Subir un archivo de prueba
    s3.put_object(
        Bucket=BUCKET,
        Key=ARCHIVO,
        Body=b"Conexion exitosa entre EC2 y S3"
    )

    print("Archivo subido correctamente")

    # Leer el archivo desde S3
    respuesta = s3.get_object(
        Bucket=BUCKET,
        Key=ARCHIVO
    )

    contenido = respuesta["Body"].read().decode("utf-8")
    print("Contenido:", contenido)

except NoCredentialsError:
    print("No se encontraron credenciales del rol IAM")

except ClientError as error:
    print("Error de AWS:", error)
